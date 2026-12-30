from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from travelmind.budget import Basis, Category, CostItem, Verdict, calculate_budget
from travelmind.contracts import FactStatus, Money, TripRequirements


def trip(maximum: int | None = 3_500_000, days: int = 4, guests: int = 5) -> TripRequirements:
    budget = None if maximum is None else {"maximum": maximum, "currency": "VND"}
    return TripRequirements(
        origin="A",
        destination="B",
        start_date=date(2027, 1, 15),
        duration_days=days,
        guest_count=guests,
        budget_per_person=budget,
    )


def cost(category: Category, amount: int, basis: Basis = Basis.GROUP, times: int = 1) -> CostItem:
    money = Money(amount=amount, currency="VND")
    return CostItem.from_user(category, category.value, basis, money, times=times)


def missing(category: Category) -> CostItem:
    return CostItem(
        category=category,
        label=f"{category} unknown",
        basis=Basis.PERSON,
        amount=None,
        status=FactStatus.MISSING,
    )


def complete(**changes: int) -> list[CostItem]:
    amounts = {c.value: 1000 for c in Category if c is not Category.OTHER} | changes
    return [cost(Category(name), amount) for name, amount in amounts.items()]


@pytest.mark.parametrize(
    ("basis", "times", "expected"),
    [
        (Basis.GROUP, 1, 100),
        (Basis.GROUP_PER_NIGHT, 1, 300),  # 3 nights
        (Basis.GROUP_PER_DAY, 1, 400),  # 4 days
        (Basis.PERSON, 1, 500),  # 5 people
        (Basis.PERSON, 2, 1000),  # there and back
        (Basis.PERSON_PER_DAY, 1, 2000),
    ],
)
def test_each_basis_is_multiplied_exactly(basis: Basis, times: int, expected: int) -> None:
    report = calculate_budget(trip(), [cost(Category.OTHER, 100, basis, times)])

    assert report.known_total == Decimal(expected)


def test_full_trip_within_budget() -> None:
    items = [
        cost(Category.TRANSPORT, 300_000, Basis.PERSON, 2),  # 3,000,000
        cost(Category.ACCOMMODATION, 2_000_000, Basis.GROUP_PER_NIGHT),  # 6,000,000
        cost(Category.FOOD, 250_000, Basis.PERSON_PER_DAY),  # 5,000,000
        cost(Category.LOCAL_TRAVEL, 500_000, Basis.GROUP_PER_DAY),  # 2,000,000
        cost(Category.ACTIVITIES, 100_000, Basis.PERSON),  # 500,000
    ]

    report = calculate_budget(trip(), items)

    assert report.known_total == Decimal(16_500_000)
    assert report.known_per_person == Decimal(3_300_000)
    assert report.by_category[Category.ACCOMMODATION] == Decimal(6_000_000)
    assert (report.verdict, report.missing, report.is_complete) == (Verdict.WITHIN, (), True)


def test_missing_cost_is_never_counted_as_zero() -> None:
    items = [c for c in complete() if c.category is not Category.FOOD]

    report = calculate_budget(trip(), [*items, missing(Category.FOOD)])

    assert report.verdict is Verdict.UNKNOWN
    assert report.missing == ("food unknown",)
    assert Category.FOOD not in report.by_category
    assert report.lines[-1].group_total is None


def test_category_with_no_item_is_missing() -> None:
    report = calculate_budget(trip(), [cost(Category.TRANSPORT, 1000)])

    assert report.missing == ("accommodation", "food", "activities", "local_travel")
    assert report.verdict is Verdict.UNKNOWN


def test_day_trip_needs_no_accommodation() -> None:
    items = [c for c in complete() if c.category is not Category.ACCOMMODATION]

    assert calculate_budget(trip(days=1), items).verdict is Verdict.WITHIN


def test_a_free_activity_is_zero_not_missing() -> None:
    report = calculate_budget(trip(), complete(activities=0))

    assert report.verdict is Verdict.WITHIN


@pytest.mark.parametrize(
    ("transport", "verdict", "over_by"),
    [
        (996_000, Verdict.WITHIN, None),  # total is exactly 5 x 200,000
        (996_001, Verdict.OVER, Decimal(1)),
    ],
)
def test_limit_is_exact(transport: int, verdict: Verdict, over_by: Decimal | None) -> None:
    report = calculate_budget(trip(maximum=200_000), complete(transport=transport))

    assert (report.verdict, report.over_by_per_person) == (verdict, over_by)


def test_over_budget_is_reported_even_with_costs_missing() -> None:
    report = calculate_budget(trip(maximum=100), [cost(Category.TRANSPORT, 1000)])

    assert report.verdict is Verdict.OVER
    assert report.over_by_per_person == Decimal(100)
    assert not report.is_complete


def test_per_person_is_rounded_up() -> None:
    report = calculate_budget(trip(guests=3), [cost(Category.OTHER, 100)])

    assert report.known_per_person == Decimal(34)


def test_other_currency_is_not_converted() -> None:
    dollars = CostItem.from_user(
        Category.ACTIVITIES, "Tour", Basis.GROUP, Money(amount=Decimal(10), currency="USD")
    )
    items = [c for c in complete() if c.category is not Category.ACTIVITIES]

    report = calculate_budget(trip(), [*items, dollars])

    assert report.known_total == Decimal(4000)
    assert report.missing == ("Tour",)
    assert report.warnings == ("Tour is in USD, not VND",)
    assert report.verdict is Verdict.UNKNOWN


def test_without_a_budget_there_is_no_verdict() -> None:
    assert calculate_budget(trip(maximum=None), complete()).verdict is Verdict.NO_BUDGET


@pytest.mark.parametrize(
    "changes",
    [
        {"amount": None},
        {"status": "missing"},
        {"source_ids": []},
        {"times": 0},
        {"amount": {"amount": -1, "currency": "VND"}},
    ],
)
def test_rejects_unsupported_costs(changes: dict[str, Any]) -> None:
    data = cost(Category.FOOD, 1).model_dump() | changes

    with pytest.raises(ValidationError):
        CostItem.model_validate(data)
