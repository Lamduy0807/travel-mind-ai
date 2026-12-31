"""Runs planning jobs in the background. Needs PostgreSQL and Redis.

uv run python scripts/worker.py          # real services: each plan costs about US$0.11
uv run python scripts/worker.py --fake   # made-up answers, free
"""

import argparse
import asyncio
import logging
from contextlib import suppress

from redis.asyncio import Redis
from redis.exceptions import RedisError

from travelmind.config import Settings
from travelmind.jobs.worker import serve
from travelmind.runtime import run


async def main() -> int:
    parser = argparse.ArgumentParser(description="Run planning jobs.")
    parser.add_argument("--fake", action="store_true", help="free, made-up answers")
    args = parser.parse_args()
    settings = Settings()
    try:
        async with Redis.from_url(settings.redis_url, socket_connect_timeout=5) as redis:
            await redis.ping()
    except (RedisError, OSError):
        print("Redis is not reachable. Start it with: docker compose up -d --wait")
        return 1
    await serve(settings, fake=args.fake)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    with suppress(KeyboardInterrupt, asyncio.CancelledError):
        raise SystemExit(run(main()))
