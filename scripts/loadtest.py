"""Measures how a running server copes. Use it only against a server with a fake worker.

LOADTEST_PASSWORD=... uv run python scripts/loadtest.py https://mypc.tail1234.ts.net you@example.com

It signs in once, starts three plans (the most one account may run), then reads them from many
places at once. It stays under the limit on requests per minute, so that what is measured is the
server and not the limit.
"""

import argparse
import asyncio
import os
import statistics
import sys
import time

import httpx2

TRIP = {
    "origin": "Example City",
    "destination": "Example Town",
    "start_date": "2027-03-15",
    "duration_days": 3,
    "guest_count": 2,
}
PLANS = "/api/v1/plans"


def percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


async def main(args: argparse.Namespace) -> int:
    password = os.environ.get("LOADTEST_PASSWORD")
    if not password:
        print("Set LOADTEST_PASSWORD to the password of the test account.")
        return 2
    async with httpx2.AsyncClient(
        base_url=args.url, verify=not args.self_signed, timeout=30
    ) as client:
        login = {"email": args.email, "password": password}
        (await client.post("/api/v1/auth/login", json=login)).raise_for_status()

        started = time.monotonic()
        runs = []
        for _ in range(3):
            reply = await client.post(PLANS, json={"requirements": TRIP})
            reply.raise_for_status()
            runs.append(reply.json()["run_id"])
        waiting = set(runs)
        while waiting and time.monotonic() - started < 120:
            await asyncio.sleep(2)
            for run_id in list(waiting):
                status = (await client.get(f"{PLANS}/{run_id}")).json()["status"]
                if status not in ("queued", "running"):
                    print(f"plan finished as {status} after {time.monotonic() - started:.1f}s")
                    waiting.discard(run_id)
        if waiting:
            print(f"{len(waiting)} plan(s) did not finish in 120 seconds")
            return 1

        times: list[float] = []
        errors: dict[int, int] = {}
        slots = asyncio.Semaphore(args.concurrency)

        async def read(number: int) -> None:
            async with slots:
                before = time.monotonic()
                reply = await client.get(f"{PLANS}/{runs[number % len(runs)]}")
                times.append(time.monotonic() - before)
                if reply.status_code != 200:
                    errors[reply.status_code] = errors.get(reply.status_code, 0) + 1

        before = time.monotonic()
        await asyncio.gather(*(read(n) for n in range(args.requests)))
        took = time.monotonic() - before

        for run_id in runs:  # leave no test plans behind
            await client.delete(f"{PLANS}/{run_id}")

    print(f"{len(times)} reads, {args.concurrency} at once, in {took:.1f}s "
          f"({len(times) / took:.0f} a second)")  # fmt: skip
    print(f"median {statistics.median(times) * 1000:.0f} ms, "
          f"95th percentile {percentile(times, 0.95) * 1000:.0f} ms, "
          f"slowest {max(times) * 1000:.0f} ms")  # fmt: skip
    print(f"errors: {errors or 'none'}")
    return 1 if errors else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Load test a server that uses a fake worker.")
    parser.add_argument("url")
    parser.add_argument("email")
    parser.add_argument("--requests", type=int, default=250)
    parser.add_argument("--concurrency", type=int, default=25)
    parser.add_argument(
        "--self-signed", action="store_true", help="accept a certificate the server made itself"
    )
    sys.exit(asyncio.run(main(parser.parse_args())))
