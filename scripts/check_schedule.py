"""Shows the schedule checks on a deliberately broken, made-up plan. Free.

uv run python scripts/check_schedule.py
"""

from datetime import UTC, date, datetime, time

from travelmind.contracts import Source, SourceType, TripRequirements
from travelmind.schedule import Day, ItemKind, ScheduleItem, check_schedule
from travelmind.tools.maps import Place

SOURCE = Source(
    id="example",
    type=SourceType.THIRD_PARTY,
    title="Made-up example",
    url="https://example.com/",
    retrieved_at=datetime(2026, 1, 1, tzinfo=UTC),
)


def visit(name: str, start: time, end: time, closes: time | None = None) -> ScheduleItem:
    place = Place(name=name, address=name, latitude=0, longitude=0, source=SOURCE)
    return ScheduleItem(
        kind=ItemKind.ACTIVITY, name=name, start=start, end=end, place=place, closes=closes
    )


def main() -> None:
    trip = TripRequirements(
        origin="Example City",
        destination="Example Town",
        start_date=date(2027, 1, 15),
        duration_days=2,
        guest_count=2,
    )
    day = Day(
        date=date(2027, 1, 15),
        items=(
            visit("Example Lake", time(9), time(11)),
            visit("Example Falls", time(10, 30), time(12)),  # starts before the lake ends
            visit("Example Museum", time(12, 10), time(18), closes=time(17)),
        ),
    )
    print("Pretend every journey takes 40 minutes by car.\n")
    for item in day.items:
        print(f"  {item.start:%H:%M}-{item.end:%H:%M}  {item.name}")
    print("\nProblems found:")
    for found in check_schedule([day], trip, lambda _a, _b: 40):
        print(f"  {found.item}: {found.problem} ({found.detail})")


if __name__ == "__main__":
    main()
