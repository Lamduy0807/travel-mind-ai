"""Live accommodation search. It costs about US$0.03 (two web searches).

uv run python scripts/stays.py "Đà Lạt" --bedrooms 3
uv run python scripts/stays.py "Đà Lạt" --bedrooms 3 --stay "Nhà thử:2:1500000"
"""

import argparse
import asyncio
import sys
from datetime import date
from decimal import Decimal

from travelmind.agents.accommodation import AccommodationAgent, Fit, Stay, UserStay
from travelmind.config import Settings
from travelmind.contracts import (
    AccommodationPreference,
    AccommodationType,
    Money,
    TripRequirements,
)
from travelmind.llm import ClaudeClient
from travelmind.tools import ClaudeWebSearch

TITLES = {
    Fit.SUITABLE: "Meets your needs",
    Fit.UNCONFIRMED: "Unconfirmed",
    Fit.REJECTED: "Rejected",
}


def parse_stay(text: str) -> UserStay:
    """name:bedrooms:price per night in VND. Bedrooms and price may be left empty."""
    name, bedrooms, price = text.split(":")
    return UserStay(
        name=name,
        bedrooms=int(bedrooms) if bedrooms else None,
        price_per_night=Money(amount=Decimal(price), currency="VND") if price else None,
    )


def price(stay: Stay) -> str:
    low, high = stay.price_low, stay.price_high
    if low is None or high is None:
        return "price not verified"
    if low == high:
        return f"{low.amount:,} {low.currency} a night"
    return f"{low.amount:,} to {high.amount:,} {low.currency} a night"


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination")
    parser.add_argument("--bedrooms", type=int, default=3)
    parser.add_argument("--stay", action="append", default=[], type=parse_stay)
    args = parser.parse_args()

    client = ClaudeClient.from_settings(Settings())
    trip = TripRequirements(
        origin="TP.HCM",
        destination=args.destination,
        start_date=date(2027, 1, 15),
        duration_days=4,
        guest_count=5,
        accommodation=AccommodationPreference(
            type=AccommodationType.ENTIRE_HOME, minimum_bedrooms=args.bedrooms
        ),
    )
    agent = AccommodationAgent(client, ClaudeWebSearch(client))
    result = await agent.run(trip, user_stays=args.stay)
    if result.data is None:
        print("No result.")
        return 1
    print(f"status={result.status} time={result.execution_time_ms}ms")
    for fit in Fit:
        print(f"\n{TITLES[fit]}:")
        for stay in result.data.with_fit(fit):
            ids = ",".join(stay.source_ids)
            rooms = "?" if stay.bedrooms is None else stay.bedrooms
            print(f"- {stay.name} | {rooms} bedrooms | {price(stay)} [{ids}] ({stay.status})")
            if stay.reason:
                print(f"    {stay.reason}")
            if stay.quote:
                print(f"    page says: {' '.join(stay.quote.split())[:160]}")
    print("\nSources:")
    for source in result.sources:
        print(f"  [{source.id}] {source.url or source.title}")
    for warning in result.warnings:
        print(f"Warning: {warning}")
    usage = client.usage
    searches = sum(record.web_searches for record in usage.records)
    print(f"\nmodel={client.model} searches={searches} cost=US${usage.total_cost_usd:.5f}")
    return 0 if result.data.stays else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(asyncio.run(main()))
