"""Schedule rules and the itinerary agent. No network or model is used."""

import asyncio
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import pytest

from travelmind.agents.activities import Activity
from travelmind.agents.itinerary import ItineraryAgent, ItineraryData
from travelmind.contracts import (
    AgentResult,
    AgentStatus,
    Source,
    SourceType,
    TripRequirements,
)
from travelmind.llm import FakeLLMClient, LLMError
from travelmind.schedule import (
    Day,
    ItemKind,
    Problem,
    ScheduleItem,
    check_schedule,
    travel_needed,
)
from travelmind.tools.http import ProviderError
from travelmind.tools.maps import Place, Route

START = date(2027, 1, 15)
TRIP = TripRequirements(
    origin="A", destination="B", start_date=START, duration_days=3, guest_count=2
)
SOURCE = Source(
    id="s1",
    type=SourceType.THIRD_PARTY,
    title="Test",
    url="https://example.com/",
    retrieved_at=datetime(2026, 12, 1, tzinfo=UTC),
)


def place(name: str) -> Place:
    return Place(name=name, address=name, latitude=11.9, longitude=108.4, source=SOURCE)


def item(name: str, start: str, end: str, **more: Any) -> ScheduleItem:
    values: dict[str, Any] = {"kind": ItemKind.ACTIVITY, "place": place(name)} | more
    return ScheduleItem(
        name=name, start=time.fromisoformat(start), end=time.fromisoformat(end), **values
    )


def problems(*items: ScheduleItem, car: int | None = 20, day: date = START) -> list[Problem]:
    found = check_schedule([Day(date=day, items=items)], TRIP, lambda _a, _b: car)
    return [v.problem for v in found]


def test_travel_needs_a_margin_over_the_car_estimate() -> None:
    assert travel_needed(20) == 36
    assert travel_needed(0) == 10


def test_a_valid_day_has_no_problems() -> None:
    meal = item("lunch", "11:00", "12:00", kind=ItemKind.MEAL, place=None)

    assert problems(item("a", "09:00", "11:00"), meal, item("b", "12:36", "14:00")) == []


def test_overlaps_are_found_even_when_one_item_covers_several() -> None:
    long = item("long", "09:00", "17:00", place=None, kind=ItemKind.MEAL)

    found = problems(long, item("a", "10:00", "11:00"), item("b", "15:00", "16:00"), car=0)

    assert found == [Problem.OVERLAP, Problem.OVERLAP]


def test_too_little_time_to_travel_is_found() -> None:
    assert problems(item("a", "09:00", "10:00"), item("b", "10:35", "11:00")) == [
        Problem.NOT_ENOUGH_TRAVEL_TIME
    ]


def test_a_meal_does_not_count_as_travel_time() -> None:
    meal = item("lunch", "10:00", "11:00", kind=ItemKind.MEAL, place=None)

    found = problems(item("a", "09:00", "10:00"), meal, item("b", "11:10", "12:00"))

    assert found == [Problem.NOT_ENOUGH_TRAVEL_TIME]


def test_an_unknown_travel_time_is_not_called_a_violation() -> None:
    assert problems(item("a", "09:00", "10:00"), item("b", "10:00", "11:00"), car=None) == []


@pytest.mark.parametrize(
    ("items", "day", "problem"),
    [
        (item("a", "07:00", "09:00", opens=time(8), closes=time(17)), START, Problem.CLOSED),
        (item("a", "16:00", "18:00", opens=time(8), closes=time(17)), START, Problem.CLOSED),
        (item("a", "16:00", "18:00", closes=time(17)), START, Problem.CLOSED),
        (item("a", "07:00", "09:00", opens=time(8)), START, Problem.CLOSED),
        (item("a", "10:00", "09:00"), START, Problem.BAD_TIMES),
        (item("a", "09:00", "10:00"), START + timedelta(days=3), Problem.OUTSIDE_TRIP),
    ],
)
def test_other_rules(items: ScheduleItem, day: date, problem: Problem) -> None:
    assert problems(items, day=day) == [problem]


def activity(
    name: str, opens: int | None = None, closes: int | None = None, **more: Any
) -> Activity:
    values: dict[str, Any] = {"location": place(name)} | more
    return Activity(
        name=name,
        opening_hours=None,
        opens=time(opens) if opens is not None else None,
        closes=time(closes) if closes is not None else None,
        hours_source_id=None,
        fee_low=None,
        fee_high=None,
        fee_source_id=None,
        source_ids=("s1",),
        **values,
    )


class Maps:
    def __init__(self, *, car: int = 20, fails: bool = False) -> None:
        self.car = car
        self.fails = fails
        self.calls = 0

    async def find_place(self, query: str, *, country: str | None = "vn") -> Place | None:
        raise AssertionError("the itinerary agent does not search for places")

    async def route(self, start: Place, end: Place) -> Route | None:
        self.calls += 1
        if self.fails:
            raise ProviderError("maps are down")
        return Route(distance_km=5, duration_minutes=self.car, source=SOURCE)


def plan(*days: list[tuple[str, int]]) -> dict[str, Any]:
    return {
        "days": [
            {"day": n, "visits": [{"activity_id": i, "minutes": m} for i, m in visits]}
            for n, visits in enumerate(days, start=1)
        ]
    }


def run(answer: Any, *activities: Activity, maps: Maps | None = None) -> AgentResult[ItineraryData]:
    agent = ItineraryAgent(FakeLLMClient([answer]), maps or Maps())
    return asyncio.run(agent.run(TRIP, activities))


def times(result: AgentResult[ItineraryData], day: int) -> list[tuple[str, str, str]]:
    """Visits and meals; the free time between them has its own tests."""
    assert result.data is not None
    return [
        (i.name, f"{i.start:%H:%M}", f"{i.end:%H:%M}")
        for i in result.data.days[day - 1].items
        if i.kind is not ItemKind.FREE
    ]


def test_code_sets_times_with_travel_and_meals() -> None:
    result = run(plan([], [("a1", 120), ("a2", 120)]), activity("one"), activity("two"))

    assert result.status is AgentStatus.SUCCESS
    assert result.data is not None
    assert result.data.violations == ()
    assert times(result, 2) == [
        ("one", "08:00", "10:00"),
        ("lunch", "11:30", "12:30"),
        ("two", "13:10", "15:10"),  # 36 minutes of travel, rounded up to five
        ("dinner", "17:30", "18:30"),
    ]
    assert result.facts[0].value == "20"
    assert [s.id for s in result.sources] == ["route-1"]


def test_the_first_and_last_day_are_shorter() -> None:
    result = run(
        plan([("a1", 60)], [], [("a2", 240), ("a3", 240)]),
        activity("one"),
        activity("two"),
        activity("three"),
    )

    assert times(result, 1)[1] == ("one", "13:00", "14:00")  # arrive 12:00, lunch first
    # "three" does not fit the last day as long as asked, so it gets a shorter visit on another.
    assert times(result, 2)[0] == ("three", "08:00", "09:00")


def test_opening_hours_are_kept() -> None:
    result = run(
        plan([], [("a1", 60), ("a2", 60)]),
        activity("late", opens=10, closes=17),
        activity("morning", opens=6, closes=10),
    )

    # Asked for after "late", "morning" would be closed, so code puts it before.
    assert times(result, 2)[:2] == [("morning", "08:00", "09:00"), ("late", "10:00", "11:00")]
    assert result.data is not None
    assert result.data.violations == ()


def test_a_skipped_visit_does_not_move_the_meals() -> None:
    result = run(
        plan([], [("a1", 240), ("a2", 240), ("a3", 60)]),
        activity("one"),
        activity("early", closes=12),
        activity("three"),
    )

    assert times(result, 2) == [
        ("one", "08:00", "12:00"),
        ("lunch", "12:00", "13:00"),
        ("three", "13:40", "14:40"),
        ("dinner", "17:30", "18:30"),
    ]


def test_bad_choices_from_the_model_are_ignored_or_bounded() -> None:
    result = run(plan([], [("a1", 9999), ("a1", 60), ("zz", 60)]), activity("one"))

    assert [t for t in times(result, 2) if t[0] == "one"] == [("one", "08:00", "12:00")]


def test_activities_left_out_are_listed_with_a_reason() -> None:
    result = run(
        plan([], [("a1", 60)]), activity("one"), activity("two"), activity("x", location=None)
    )

    assert result.data is not None
    assert [(u.name, u.reason) for u in result.data.unscheduled] == [
        ("x", "its location is not known"),
    ]
    assert "two" in [
        name for name, _, _ in times(result, 2)
    ]  # left out by the model, added by code


def test_an_unknown_route_leaves_a_gap_and_says_so() -> None:
    result = run(
        plan([], [("a1", 60), ("a2", 60)]),
        activity("one"),
        activity("two"),
        maps=Maps(fails=True),
    )

    assert result.status is AgentStatus.PARTIAL
    assert result.data is not None
    second = next(i for i in result.data.days[1].items if i.name == "two")
    assert (f"{second.start:%H:%M}", second.travel_minutes) == ("09:30", None)
    assert "travel time is not verified" in second.notes


@pytest.mark.parametrize("answer", [LLMError("bad reply"), plan([], [])])
def test_no_usable_plan_is_a_failure(answer: Any) -> None:
    result = run(answer, activity("one"))

    assert result.status is AgentStatus.FAILED
    assert result.warnings


def test_nothing_to_plan_makes_no_model_call() -> None:
    llm = FakeLLMClient()

    result = asyncio.run(ItineraryAgent(llm, Maps()).run(TRIP, ()))

    assert result.status is AgentStatus.FAILED
    assert llm.requests == []


def gaps(result: AgentResult[ItineraryData], day: int) -> list[tuple[str, str]]:
    assert result.data is not None
    return [
        (f"{i.start:%H:%M}", f"{i.end:%H:%M}")
        for i in result.data.days[day - 1].items
        if i.kind is ItemKind.FREE
    ]


def test_a_long_gap_nothing_fits_is_called_free_time() -> None:
    result = run(plan([], [("a1", 60)]), activity("one"))

    assert gaps(result, 2) == [("09:00", "11:30"), ("12:30", "17:30"), ("18:30", "21:00")]
    assert result.data is not None
    assert result.data.violations == ()


def test_a_place_far_from_the_days_others_is_not_added() -> None:
    far = place("far").model_copy(update={"latitude": place("far").latitude + 1})
    result = run(plan([("a1", 60)]), activity("one"), activity("two", location=far))

    assert result.data is not None
    assert "two" not in [name for name, _, _ in times(result, 1)]


def test_a_place_with_unknown_hours_is_not_added_late_in_the_day() -> None:
    late = TRIP.model_copy(update={"departure_time": time(18), "transport_preference": "tàu"})
    agent = ItineraryAgent(FakeLLMClient([plan([("a1", 60)])]), Maps())
    result = asyncio.run(agent.run(late, (activity("one"), activity("two"))))

    assert "two" not in [name for name, _, _ in times(result, 1)]
