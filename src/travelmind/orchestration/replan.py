"""What a requested change means: which work has to be done again. Code only."""

from datetime import time
from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator

from travelmind.contracts import Motorbike, TripRequirements
from travelmind.contracts.base import Contract, ShortText
from travelmind.extraction import TripDraft
from travelmind.motorbike import by_motorbike

MAX_CHANGES = 5  # each asks a model, which costs money
MAX_EDITS = 30  # edits by hand ask no model
MAX_VISITS_PER_DAY = 12


class Action(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"
    CHANGE = "change"
    EDIT = "edit"  # the organizer arranged the days themselves


class PlannedVisit(Contract):
    """An activity found earlier, or the name of another place to look up."""

    name: ShortText
    minutes: int = Field(ge=15, le=480)


class Decision(Contract):
    action: Action
    text: str | None = Field(default=None, min_length=1, max_length=1000)  # "7 triệu mỗi người"
    remove: tuple[ShortText, ...] = ()  # activity names to leave out
    motorbike: Motorbike | None = None  # prices for riding there
    departure_time: time | None = None
    return_time: time | None = None
    # For an edit: every day of the trip, with its visits in the order wanted.
    days: tuple[tuple[PlannedVisit, ...], ...] | None = Field(default=None, max_length=30)

    @model_validator(mode="after")
    def _change_says_what(self) -> Self:
        given = (self.text, self.motorbike, self.departure_time, self.return_time)
        wants = bool(self.remove) or any(value is not None for value in given)
        if wants is not (self.action is Action.CHANGE):
            raise ValueError(
                "a change, and only a change, needs text or activities to remove"
                " (or prices or times)"
            )
        if (self.days is not None) is not (self.action is Action.EDIT):
            raise ValueError("an edit, and only an edit, needs the days")
        if self.days and any(len(day) > MAX_VISITS_PER_DAY for day in self.days):
            raise ValueError(f"at most {MAX_VISITS_PER_DAY} visits a day")
        return self


def changed_fields(old: TripRequirements, new: TripRequirements) -> list[str]:
    return [
        name for name in TripRequirements.model_fields if getattr(old, name) != getattr(new, name)
    ]


def agents_to_rerun(old: TripRequirements, new: TripRequirements) -> list[str]:
    """Only the research that the change makes stale. A budget or group size change needs none."""
    changed = set(changed_fields(old, new))
    if "destination" in changed:
        return ["research", "transport", "accommodation", "activities"]
    agents = []
    if "start_date" in changed and old.start_date.month != new.start_date.month:
        agents.append("research")
    if "origin" in changed or by_motorbike(old) is not by_motorbike(new):
        agents.append("transport")
    if "accommodation" in changed or (old.nights == 0) is not (new.nights == 0):
        agents.append("accommodation")
    return agents


def needs_new_days(old: TripRequirements, new: TripRequirements) -> bool:
    changed = set(changed_fields(old, new))
    moves = {"destination", "start_date", "duration_days", "departure_time", "return_time"}
    # With a departure time, how and from where the group travels decides when it arrives.
    if new.departure_time is not None:
        moves |= {"origin", "transport_preference"}
    return bool(moves & changed)


def draft_from(requirements: TripRequirements, language: str) -> TripDraft:
    """For a trip that was given as fields, so that a change in words can be merged into it."""
    budget = requirements.budget_per_person
    stay = requirements.accommodation
    values = dict.fromkeys(TripDraft.model_fields) | {
        "language": "en" if language == "en" else "vi",
        "origin": requirements.origin,
        "destination": requirements.destination,
        "start_day": requirements.start_date.day,
        "start_month": requirements.start_date.month,
        "start_year": requirements.start_date.year,
        "duration_days": requirements.duration_days,
        "guest_count": requirements.guest_count,
        "transport_preference": requirements.transport_preference,
        "accommodation_type": stay.type if stay else None,
        "minimum_bedrooms": stay.minimum_bedrooms if stay else None,
    }
    if budget is not None:
        values |= {
            "budget_min": None if budget.minimum is None else int(budget.minimum),
            "budget_max": int(budget.maximum),
            "budget_basis": "per_person",
            "currency": budget.currency,
        }
    return TripDraft.model_validate(values)
