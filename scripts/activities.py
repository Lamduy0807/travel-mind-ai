"""Live activity search with map lookups. It costs about US$0.03 (two web searches).

uv run python scripts/activities.py "Đà Lạt"
"""

import asyncio
import sys
from datetime import date
from pathlib import Path

from travelmind.agents.activities import Activity, ActivityAgent
from travelmind.config import Settings
from travelmind.contracts import TripRequirements
from travelmind.llm import ClaudeClient
from travelmind.tools import ClaudeWebSearch
from travelmind.tools.http import JsonClient
from travelmind.tools.maps import OsmMaps

CACHE = Path(__file__).resolve().parent.parent / ".cache" / "http"


def show(activity: Activity) -> None:
    hours = activity.opening_hours or "hours not verified"
    low, high = activity.fee_low, activity.fee_high
    if low is None or high is None:
        fee = "fee not verified"
    elif low == high:
        fee = f"{low.amount:,} VND"
    else:
        fee = f"{low.amount:,} to {high.amount:,} VND"
    print(f"- {activity.name} | {hours} | {fee} [{','.join(activity.source_ids)}]")
    if activity.location:
        print(f"    map: {activity.location.address[:120]}")


async def main() -> int:
    client = ClaudeClient.from_settings(Settings())
    maps = OsmMaps(JsonClient(cache_dir=CACHE))
    # Only the destination is used; the other values are required by the contract.
    trip = TripRequirements(
        origin="TP.HCM",
        destination=" ".join(sys.argv[1:]) or "Đà Lạt",
        start_date=date(2027, 1, 15),
        duration_days=4,
        guest_count=5,
    )
    result = await ActivityAgent(client, ClaudeWebSearch(client), maps).run(trip)
    if result.data is None:
        print("No result.")
        return 1
    print(f"status={result.status} time={result.execution_time_ms}ms\n\nWith a location:")
    for activity in result.data.activities:
        show(activity)
    print("\nLocation not found:")
    for activity in result.data.unlocated:
        show(activity)
    print("\nSources:")
    for source in result.sources:
        print(f"  [{source.id}] {source.url}")
    for warning in result.warnings:
        print(f"Warning: {warning}")
    usage = client.usage
    searches = sum(record.web_searches for record in usage.records)
    print(f"\nmodel={client.model} searches={searches} cost=US${usage.total_cost_usd:.5f}")
    return 0 if result.data.activities else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(asyncio.run(main()))
