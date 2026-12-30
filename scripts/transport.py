"""Live transport options. It costs about US$0.03 (two web searches).

uv run python scripts/transport.py "TP.HCM" "Đà Lạt"
uv run python scripts/transport.py "TP.HCM" "Đà Lạt" --fare "bus:Nhà xe của tôi:250000"
"""

import argparse
import asyncio
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

from travelmind.agents.transport import Mode, TransportAgent, TransportOption, UserFare
from travelmind.config import Settings
from travelmind.contracts import Money, TripRequirements
from travelmind.llm import ClaudeClient
from travelmind.tools import ClaudeWebSearch
from travelmind.tools.http import JsonClient
from travelmind.tools.maps import OsmMaps

CACHE = Path(__file__).resolve().parent.parent / ".cache" / "http"


def parse_fare(text: str) -> UserFare:
    """mode:label:price in VND, one way per person."""
    mode, label, amount = text.split(":")
    return UserFare(
        mode=Mode(mode),
        label=label,
        price_per_person=Money(amount=Decimal(amount), currency="VND"),
    )


def price(option: TransportOption) -> str:
    low, high = option.price_low, option.price_high
    if low is None or high is None:
        return "price not verified"
    if low == high:
        return f"{low.amount:,} {low.currency}"
    return f"{low.amount:,} to {high.amount:,} {low.currency}"


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("destination")
    parser.add_argument("--fare", action="append", default=[], type=parse_fare)
    args = parser.parse_args()

    client = ClaudeClient.from_settings(Settings())
    agent = TransportAgent(client, ClaudeWebSearch(client), OsmMaps(JsonClient(cache_dir=CACHE)))
    # Only the two places are used; the other values are required by the contract.
    trip = TripRequirements(
        origin=args.origin,
        destination=args.destination,
        start_date=date(2027, 1, 15),
        duration_days=4,
        guest_count=5,
    )
    result = await agent.run(trip, user_fares=args.fare)
    if result.data is None:
        print("No result.")
        return 1
    print(f"status={result.status} time={result.execution_time_ms}ms\n")
    for option in result.data.options:
        ids = ",".join(option.source_ids)
        name = option.operator or "(no operator named)"
        print(f"- {option.mode} | {name} | {price(option)} [{ids}] ({option.status})")
        if option.quote:
            print(f"    page says: {' '.join(option.quote.split())[:160]}")
    road = result.data.road
    if road:
        print(f"\nBy road: {road.distance_km} km, about {road.duration_minutes} min (no traffic)")
    print("\nSources:")
    for source in result.sources:
        print(f"  [{source.id}] {source.url or source.title}")
    for warning in result.warnings:
        print(f"Warning: {warning}")
    usage = client.usage
    searches = sum(record.web_searches for record in usage.records)
    print(f"\nmodel={client.model} searches={searches} cost=US${usage.total_cost_usd:.5f}")
    return 0 if result.data.options else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(asyncio.run(main()))
