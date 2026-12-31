"""The day-by-day schedule and the rules it must follow. Code only, never a model.

Times are the destination's local time. Travel times come from the map service, for a car without
traffic, so a margin is added on top.
"""

import math
from collections.abc import Callable, Sequence
from datetime import date, time
from enum import StrEnum

from travelmind.contracts import TripRequirements
from travelmind.contracts.base import Contract, ShortText
from travelmind.tools.maps import Place

# Car estimates are optimistic, and parking and finding the entrance take time.
TRAVEL_FACTOR = 1.3
TRAVEL_MARGIN_MINUTES = 10

# Minutes by car between two places, or None when nobody knows.
TravelTimes = Callable[[Place, Place], int | None]


class ItemKind(StrEnum):
    ACTIVITY = "activity"
    MEAL = "meal"
    FREE = "free"  # a long gap nothing was found for


class ScheduleItem(Contract):
    kind: ItemKind
    name: ShortText
    start: time
    end: time
    place: Place | None = None
    opens: time | None = None
    closes: time | None = None
    travel_minutes: int | None = None  # by car from the previous place that day
    notes: tuple[str, ...] = ()


class Day(Contract):
    date: date
    items: tuple[ScheduleItem, ...]


class Problem(StrEnum):
    BAD_TIMES = "ends_before_it_starts"
    OVERLAP = "overlaps"
    NOT_ENOUGH_TRAVEL_TIME = "not_enough_travel_time"
    CLOSED = "outside_opening_hours"
    OUTSIDE_TRIP = "outside_the_trip_dates"


class Violation(Contract):
    problem: Problem
    day: date
    item: ShortText
    detail: str


def minutes(value: time) -> int:
    return value.hour * 60 + value.minute


def travel_needed(car_minutes: int) -> int:
    return math.ceil(car_minutes * TRAVEL_FACTOR) + TRAVEL_MARGIN_MINUTES


def check_schedule(
    days: Sequence[Day], trip: TripRequirements, travel: TravelTimes
) -> list[Violation]:
    """Every broken rule. An unknown travel time or opening hour is not a proven violation."""
    found: list[Violation] = []

    def report(problem: Problem, day: Day, item: ScheduleItem, detail: str) -> None:
        found.append(Violation(problem=problem, day=day.date, item=item.name, detail=detail))

    for day in days:
        if not trip.start_date <= day.date <= trip.end_date:
            for item in day.items[:1]:
                report(Problem.OUTSIDE_TRIP, day, item, f"{day.date} is not part of the trip")

        ordered = sorted(day.items, key=lambda i: (i.start, i.end))
        latest: ScheduleItem | None = None  # the item that ends last so far
        previous: ScheduleItem | None = None  # the last item with a place
        meals_since = 0
        for item in ordered:
            if item.kind is ItemKind.FREE:
                continue  # nothing happens in it, so it is free for travelling too
            if item.end <= item.start:
                report(Problem.BAD_TIMES, day, item, f"{item.start:%H:%M} to {item.end:%H:%M}")
            if latest is not None and item.start < latest.end:
                report(Problem.OVERLAP, day, item, f"starts before {latest.name} ends")
            if latest is None or item.end > latest.end:
                latest = item
            if (item.opens and item.start < item.opens) or (item.closes and item.end > item.closes):
                limits = [f"from {item.opens:%H:%M}"] if item.opens else []
                limits += [f"until {item.closes:%H:%M}"] if item.closes else []
                report(Problem.CLOSED, day, item, f"open {' '.join(limits)}")

            if item.place is None:
                meals_since += max(0, minutes(item.end) - minutes(item.start))
                continue
            if previous is not None and previous.place is not None:
                car = travel(previous.place, item.place)
                free = minutes(item.start) - minutes(previous.end) - meals_since
                if car is not None and free < travel_needed(car):
                    report(
                        Problem.NOT_ENOUGH_TRAVEL_TIME,
                        day,
                        item,
                        f"{travel_needed(car)} min needed from {previous.name}, "
                        f"{max(free, 0)} free",
                    )
            previous, meals_since = item, 0
    return found
