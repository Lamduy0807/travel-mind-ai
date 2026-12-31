"""Costs, revision choices and merging. No network or model is used."""

from datetime import date, time
from decimal import Decimal

import pytest

from travelmind.agents.accommodation import Fit, Stay
from travelmind.agents.activities import Activity
from travelmind.agents.transport import Mode, TransportOption
from travelmind.budget import BudgetReport, Category, Verdict, calculate_budget
from travelmind.contracts import (
    AccommodationPreference,
    AccommodationType,
    FactStatus,
    Money,
    TripRequirements,
)
from travelmind.orchestration.merge import merge_results
from travelmind.review import Target, choose_revision, plan_costs, verdict_notes
from travelmind.schedule import Day, ItemKind, Problem, ScheduleItem, Violation

START = date(2027, 1, 15)


def trip(budget: int, **more: object) -> TripRequirements:
    return TripRequirements.model_validate(
        {
            "origin": "A",
            "destination": "B",
            "start_date": START,
            "duration_days": 3,
            "guest_count": 2,
            "budget_per_person": {"maximum": budget, "currency": "VND"},
        }
        | more
    )


def vnd(amount: int | None) -> Money | None:
    return None if amount is None else Money(amount=Decimal(amount), currency="VND")


def fare(amount: int | None) -> TransportOption:
    return TransportOption(
        mode=Mode.BUS,
        operator="Bus",
        price_low=vnd(amount),
        price_high=vnd(amount),
        status=FactStatus.MISSING if amount is None else FactStatus.ESTIMATED,
        source_ids=("s1",),
    )


def stay(amount: int, name: str = "Stay", fit: Fit = Fit.SUITABLE) -> Stay:
    return Stay(
        name=name,
        fit=fit,
        bedrooms=3,
        price_low=vnd(amount),
        price_high=vnd(amount),
        status=FactStatus.ESTIMATED,
        source_ids=("s2",),
    )


def activity(name: str, fee: int | None) -> Activity:
    return Activity(
        name=name,
        location=None,
        opening_hours=None,
        opens=None,
        closes=None,
        hours_source_id=None,
        fee_low=vnd(fee),
        fee_high=vnd(fee),
        fee_source_id=None if fee is None else "s3",
        source_ids=("s3",),
    )


def day(*names: str) -> Day:
    items = tuple(
        ScheduleItem(kind=ItemKind.ACTIVITY, name=n, start=time(9), end=time(10)) for n in names
    )
    return Day(date=START, items=items)


ACTIVITIES = [activity("cheap", 50_000), activity("dear", 200_000), activity("unknown", None)]
DAYS = [day("cheap", "dear", "unknown")]


def budget(plan: TripRequirements, fares: int = 300_000, night: int = 1_000_000) -> BudgetReport:
    items = plan_costs(plan, [fare(fares)], [stay(night)], ACTIVITIES, DAYS)
    return calculate_budget(plan, items)


def test_costs_use_the_cheapest_suitable_choices() -> None:
    report = calculate_budget(
        trip(10_000_000),
        plan_costs(
            trip(10_000_000),
            [fare(None), fare(400_000), fare(300_000)],
            [stay(500_000, "too small", Fit.REJECTED), stay(2_000_000), stay(1_000_000)],
            ACTIVITIES,
            DAYS,
        ),
    )

    assert report.by_category == {
        Category.TRANSPORT: Decimal(1_200_000),  # 300k, two people, both ways
        Category.ACCOMMODATION: Decimal(2_000_000),  # two nights
        Category.ACTIVITIES: Decimal(500_000),
    }
    assert report.verdict is Verdict.UNKNOWN
    assert {"unknown", "food", "local_travel"} <= set(report.missing)


def test_unplanned_activities_cost_nothing() -> None:
    items = plan_costs(trip(1_000_000), [], [], ACTIVITIES, [day("cheap")])

    assert [i.label for i in items] == ["cheap"]


def test_hotel_rooms_are_paid_per_room() -> None:
    wanted = AccommodationPreference(type=AccommodationType.HOTEL, minimum_bedrooms=2)

    items = plan_costs(trip(1_000_000, accommodation=wanted), [], [stay(400_000)], [], [])

    assert items[0].times == 2


def test_the_largest_cost_is_redone_first_with_a_lower_price() -> None:
    plan = trip(1_500_000)  # 3,000,000 for the group; known costs are 3,700,000
    report = budget(plan)

    revision = choose_revision(plan, report, [], ACTIVITIES, DAYS)

    assert revision is not None
    assert revision.target is Target.ACCOMMODATION
    assert revision.max_price == 650_000  # (2,000,000 - 700,000 over) for two nights


def test_each_agent_is_redone_once_then_the_review_stops() -> None:
    plan = trip(100_000)
    report = budget(plan)
    used: set[Target] = set()

    while (
        revision := choose_revision(plan, report, [], ACTIVITIES, DAYS, unavailable=used)
    ) is not None:
        assert revision.target not in used
        if revision.target is Target.ITINERARY:
            assert revision.drop_activity == "dear"
        used.add(revision.target)

    assert used == set(Target)


@pytest.mark.failure
def test_nothing_is_redone_unless_over_budget_or_broken() -> None:
    plan = trip(10_000_000)

    assert choose_revision(plan, budget(plan), [], ACTIVITIES, DAYS) is None

    broken = [Violation(problem=Problem.OVERLAP, day=START, item="x", detail="")]
    revision = choose_revision(plan, budget(plan), broken, ACTIVITIES, DAYS)
    assert revision is not None
    assert revision.target is Target.ITINERARY


def test_the_organizer_is_told_the_gap_and_the_options() -> None:
    notes = verdict_notes(budget(trip(1_000_000)))

    assert "over budget by at least 850,000 VND per person" in notes[0]
    assert "raise the budget" in notes[1]
    assert "cannot be confirmed" in verdict_notes(budget(trip(10_000_000)))[0]


def _result(name: str, **more: object) -> dict[str, object]:
    return {
        "agent_name": "a",
        "status": "success",
        "data": {"stays": [{"name": name, "source_ids": ["s1"]}]},
        "facts": [{"source_ids": ["s1"]}],
        "sources": [{"id": "s1"}],
        "warnings": [],
    } | more


def test_merging_keeps_both_runs_and_their_sources_apart() -> None:
    merged = merge_results(_result("old"), _result("new", warnings=["w"]), "stays", "r1")

    assert [s["name"] for s in merged["data"]["stays"]] == ["old", "new"]
    assert [s["source_ids"] for s in merged["data"]["stays"]] == [["s1"], ["r1-s1"]]
    assert [s["id"] for s in merged["sources"]] == ["s1", "r1-s1"]
    assert merged["warnings"] == ["w"]


@pytest.mark.failure
def test_a_failed_second_run_keeps_the_first() -> None:
    failed = _result("x", status="failed", data=None, warnings=["search failed"])

    merged = merge_results(_result("old"), failed, "stays", "r1")

    assert merged["status"] == "success"
    assert [s["name"] for s in merged["data"]["stays"]] == ["old"]
    assert merged["warnings"] == ["search failed"]
