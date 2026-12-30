"""Trip budget: totals, cost per person, and whether the trip fits. Code only, never a model.

A cost nobody has a source for stays missing. The total then reads "at least", and the trip is never
reported as fitting the budget.
"""

from collections.abc import Sequence
from decimal import ROUND_CEILING, Decimal
from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator

from travelmind.contracts import FactStatus, Money, TripRequirements
from travelmind.contracts.base import Contract, ShortText
from travelmind.contracts.money import CURRENCIES_WITHOUT_MINOR_UNIT

USER_SOURCE_ID = "user"


class Category(StrEnum):
    TRANSPORT = "transport"  # to the destination and back
    ACCOMMODATION = "accommodation"
    FOOD = "food"
    ACTIVITIES = "activities"
    LOCAL_TRAVEL = "local_travel"
    OTHER = "other"


class Basis(StrEnum):
    """What one amount pays for."""

    GROUP = "group"  # once, for everyone
    GROUP_PER_NIGHT = "group_per_night"  # such as a whole house
    GROUP_PER_DAY = "group_per_day"
    PERSON = "person"  # once, for each traveller
    PERSON_PER_DAY = "person_per_day"


class CostItem(Contract):
    category: Category
    label: ShortText
    basis: Basis
    amount: Money | None
    status: FactStatus
    source_ids: tuple[ShortText, ...] = ()
    # How many times it is paid, such as 2 for a ticket there and a ticket back.
    times: int = Field(default=1, ge=1, le=100)

    @model_validator(mode="after")
    def _status_matches_evidence(self) -> Self:
        if self.status is FactStatus.MISSING:
            if self.amount is not None:
                raise ValueError("a missing cost must not have an amount")
        elif self.amount is None:
            raise ValueError(f"a {self.status} cost needs an amount")
        elif not self.source_ids:
            raise ValueError(f"a {self.status} cost needs a source")
        return self

    @classmethod
    def from_user(
        cls, category: Category, label: str, basis: Basis, amount: Money, *, times: int = 1
    ) -> Self:
        return cls(
            category=category,
            label=label,
            basis=basis,
            amount=amount,
            status=FactStatus.USER_PROVIDED,
            source_ids=(USER_SOURCE_ID,),
            times=times,
        )


class Verdict(StrEnum):
    WITHIN = "within_budget"
    OVER = "over_budget"
    UNKNOWN = "unknown"  # some costs are missing, so it cannot be said
    NO_BUDGET = "no_budget"


class Line(Contract):
    item: CostItem
    group_total: Decimal | None  # None when the amount is missing or in another currency


class BudgetReport(Contract):
    currency: str
    lines: tuple[Line, ...]
    known_total: Decimal  # for the whole group
    known_per_person: Decimal  # rounded up, so it is never understated
    by_category: dict[Category, Decimal]
    missing: tuple[ShortText, ...]  # category or item labels without a usable amount
    has_estimates: bool
    verdict: Verdict
    over_by_per_person: Decimal | None
    warnings: tuple[str, ...]

    @property
    def is_complete(self) -> bool:
        return not self.missing


def required_categories(trip: TripRequirements) -> list[Category]:
    needed: list[Category] = [c for c in Category if c is not Category.OTHER]
    if trip.nights == 0:
        needed.remove(Category.ACCOMMODATION)
    return needed


def _times(item: CostItem, trip: TripRequirements) -> int:
    units = {
        Basis.GROUP: 1,
        Basis.GROUP_PER_NIGHT: trip.nights,
        Basis.GROUP_PER_DAY: trip.duration_days,
        Basis.PERSON: trip.guest_count,
        Basis.PERSON_PER_DAY: trip.guest_count * trip.duration_days,
    }
    return units[item.basis] * item.times


def _per_person(total: Decimal, guests: int, currency: str) -> Decimal:
    unit = Decimal(1) if currency in CURRENCIES_WITHOUT_MINOR_UNIT else Decimal("0.01")
    return (total / guests).quantize(unit, rounding=ROUND_CEILING)


def calculate_budget(
    trip: TripRequirements, items: Sequence[CostItem], *, currency: str | None = None
) -> BudgetReport:
    """Amounts are counted in one currency: the budget's, or else the first item's."""
    budget = trip.budget_per_person
    if budget is not None:
        currency = budget.currency
    elif currency is None:
        currency = next((i.amount.currency for i in items if i.amount is not None), "VND")

    lines: list[Line] = []
    by_category: dict[Category, Decimal] = {}
    missing: list[str] = []
    warnings: list[str] = []
    for item in items:
        total = None
        if item.amount is None:
            missing.append(item.label)
        elif item.amount.currency != currency:
            # Converting would need an exchange rate that nobody has given a source for.
            missing.append(item.label)
            warnings.append(f"{item.label} is in {item.amount.currency}, not {currency}")
        else:
            total = item.amount.amount * _times(item, trip)
            by_category[item.category] = by_category.get(item.category, Decimal(0)) + total
        lines.append(Line(item=item, group_total=total))

    covered = {item.category for item in items}
    missing += [c.value for c in required_categories(trip) if c not in covered]

    known = sum(by_category.values(), Decimal(0))
    per_person = _per_person(known, trip.guest_count, currency)
    over_by = None
    if budget is None:
        verdict = Verdict.NO_BUDGET
    elif known > budget.maximum * trip.guest_count:
        # Missing costs can only add to the total, so this is already certain.
        verdict = Verdict.OVER
        over_by = per_person - budget.maximum
    elif missing:
        verdict = Verdict.UNKNOWN
    else:
        verdict = Verdict.WITHIN

    return BudgetReport(
        currency=currency,
        lines=tuple(lines),
        known_total=known,
        known_per_person=per_person,
        by_category=by_category,
        missing=tuple(dict.fromkeys(missing)),
        has_estimates=any(i.status is FactStatus.ESTIMATED for i in items),
        verdict=verdict,
        over_by_per_person=over_by,
        warnings=tuple(warnings),
    )
