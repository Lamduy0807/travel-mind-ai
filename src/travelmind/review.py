"""Reviews a planned trip and decides what, if anything, to redo. Code only, never a model.

Costs use the cheapest priced transport and stay, at the top of each price range, plus the entry
fees of the planned activities. A cost nobody has a source for stays missing.
"""

from collections.abc import Collection, Sequence
from decimal import Decimal
from enum import StrEnum

from travelmind.agents.accommodation import Fit, Stay
from travelmind.agents.activities import Activity
from travelmind.agents.transport import TransportOption
from travelmind.budget import Basis, BudgetReport, Category, CostItem, Verdict
from travelmind.contracts import AccommodationType, FactStatus, Money, TripRequirements
from travelmind.contracts.base import Contract
from travelmind.motorbike import by_motorbike, motorbike_costs
from travelmind.schedule import Day, ItemKind, Violation
from travelmind.tools.maps import Route

MAX_REVISIONS = 2
_ROUND_TO = 10_000  # price ceilings sent to a search are rounded down to this


class Target(StrEnum):
    TRANSPORT = "transport"
    ACCOMMODATION = "accommodation"
    ITINERARY = "itinerary"


class Revision(Contract):
    target: Target
    reason: str
    max_price: int | None = None  # per night for a stay, one way per person for transport
    drop_activity: str | None = None


_TARGETS = {
    Category.TRANSPORT: Target.TRANSPORT,
    Category.ACCOMMODATION: Target.ACCOMMODATION,
    Category.ACTIVITIES: Target.ITINERARY,
}


def _planned(activities: Sequence[Activity], days: Sequence[Day]) -> list[Activity]:
    names = {i.name for day in days for i in day.items if i.kind is ItemKind.ACTIVITY}
    return [activity for activity in activities if activity.name in names]


def _rooms(trip: TripRequirements) -> int | None:
    """How many times a nightly price is paid: once for a whole place, per room otherwise."""
    wanted = trip.accommodation
    if wanted is None or wanted.type in (None, AccommodationType.ENTIRE_HOME):
        return 1
    return wanted.minimum_bedrooms  # None: the number of rooms to pay for is unknown


def _cost(
    category: Category,
    label: str,
    basis: Basis,
    amount: Money | None,
    status: FactStatus,
    source_ids: tuple[str, ...],
    times: int = 1,
) -> CostItem:
    if amount is None:
        return CostItem(
            category=category,
            label=label[:200],
            basis=basis,
            amount=None,
            status=FactStatus.MISSING,
        )
    return CostItem(
        category=category,
        label=label[:200],
        basis=basis,
        amount=amount,
        status=status,
        source_ids=source_ids,
        times=times,
    )


def plan_costs(
    trip: TripRequirements,
    options: Sequence[TransportOption],
    stays: Sequence[Stay],
    activities: Sequence[Activity],
    days: Sequence[Day],
    road: Route | None = None,
) -> list[CostItem]:
    items: list[CostItem] = []

    fares = [(o.price_high.amount, n, o) for n, o in enumerate(options) if o.price_high]
    if by_motorbike(trip):
        items += motorbike_costs(trip, road)
    elif fares:
        best = min(fares)[2]
        name = best.operator or best.mode.value
        items.append(
            _cost(
                Category.TRANSPORT,
                f"{name}, both ways (same price back assumed)",
                Basis.PERSON,
                best.price_high,
                best.status,
                best.source_ids,
                times=2,
            )
        )

    rooms = _rooms(trip)
    nightly = [
        (s.price_high.amount, n, s)
        for n, s in enumerate(stays)
        if s.price_high and s.fit is Fit.SUITABLE
    ]
    if trip.nights and nightly and rooms:
        stay = min(nightly)[2]
        items.append(
            _cost(
                Category.ACCOMMODATION,
                stay.name,
                Basis.GROUP_PER_NIGHT,
                stay.price_high,
                stay.status,
                stay.source_ids,
                times=rooms,
            )
        )

    for activity in _planned(activities, days):
        items.append(
            _cost(
                Category.ACTIVITIES,
                activity.name,
                Basis.PERSON,
                activity.fee_high,
                FactStatus.ESTIMATED,
                (activity.fee_source_id,) if activity.fee_source_id else (),
            )
        )
    return items


def _cap(category: Category, trip: TripRequirements, report: BudgetReport) -> int | None:
    """The unit price to ask the search for, or None when asking would be pointless."""
    assert trip.budget_per_person is not None  # noqa: S101 - only called when over budget
    spent = report.by_category[category]
    allowed = trip.budget_per_person.maximum * trip.guest_count - (report.known_total - spent)
    if allowed <= 0:
        allowed = spent / 2  # the other costs alone are too high, so just look for cheaper
    line = next(line for line in report.lines if line.item.category is category)
    assert line.item.amount is not None and line.group_total  # noqa: S101 - it has a cost
    share = line.item.amount.amount * min(allowed, spent) / line.group_total
    share = min(share, line.item.amount.amount - 1)  # always cheaper than what we have
    cap = int(share // _ROUND_TO) * _ROUND_TO
    return cap if cap > 0 else None


def choose_revision(
    trip: TripRequirements,
    report: BudgetReport,
    violations: Sequence[Violation],
    activities: Sequence[Activity],
    days: Sequence[Day],
    *,
    unavailable: Collection[Target] = (),
) -> Revision | None:
    """The one thing to redo next. Each agent is redone at most once."""
    if violations and Target.ITINERARY not in unavailable:
        return Revision(
            target=Target.ITINERARY, reason=f"{len(violations)} schedule rule(s) broken"
        )
    if report.verdict is not Verdict.OVER:
        return None

    costly = sorted(report.by_category.items(), key=lambda entry: -entry[1])
    for category, total in costly:
        target = _TARGETS.get(category)
        if target is None or target in unavailable or total <= Decimal(0):
            continue
        reason = f"over budget, and {category.value} is the largest cost left to reduce"
        if target is Target.ITINERARY:
            paid = [
                (a.fee_high.amount, n, a.name)
                for n, a in enumerate(_planned(activities, days))
                if a.fee_high and a.fee_high.amount > 0
            ]
            if paid:
                return Revision(target=target, reason=reason, drop_activity=max(paid)[2])
            continue
        cap = _cap(category, trip, report)
        if cap is not None:
            return Revision(target=target, reason=reason, max_price=cap)
    return None


def verdict_notes(report: BudgetReport) -> list[str]:
    """What to tell the organizer once there is nothing left to redo."""
    missing = ", ".join(report.missing)
    if report.verdict is Verdict.OVER:
        largest = max(report.by_category, key=lambda c: report.by_category[c])
        notes = [
            f"over budget by at least {report.over_by_per_person:,} {report.currency} per person; "
            f"the largest known cost is {largest.value}",
            "to fit: raise the budget, shorten the trip, or add a cheaper fare or stay you found",
        ]
    elif report.verdict is Verdict.UNKNOWN:
        notes = [f"the budget cannot be confirmed, not verified: {missing}"]
    else:
        notes = []
    return notes + list(report.warnings)
