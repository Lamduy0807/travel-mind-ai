"""What the organizer wants from a trip."""

from datetime import date, time, timedelta
from enum import StrEnum
from typing import Any, Self

from pydantic import Field, ValidationInfo, field_validator, model_validator

from travelmind.contracts.base import Contract, ShortText
from travelmind.contracts.money import Amount, CurrencyCode, Money, check_minor_units

MAX_DURATION_DAYS = 30
MAX_GUESTS = 30


class AccommodationType(StrEnum):
    ENTIRE_HOME = "entire_home"
    PRIVATE_ROOM = "private_room"
    HOTEL = "hotel"
    HOSTEL = "hostel"


class AccommodationPreference(Contract):
    type: AccommodationType | None = None
    minimum_bedrooms: int | None = Field(default=None, ge=1, le=MAX_GUESTS)


class BudgetPerPerson(Contract):
    """Covers the whole trip. Only the maximum is a hard limit; the minimum is a guide."""

    minimum: Amount | None = None
    maximum: Amount = Field(gt=0)
    currency: CurrencyCode

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        for amount in (self.minimum, self.maximum):
            if amount is not None:
                check_minor_units(amount, self.currency)
        if self.minimum is not None and self.minimum > self.maximum:
            raise ValueError("budget minimum is greater than the maximum")
        return self


class Motorbike(Contract):
    """What the organizer knows about riding there. Prices are theirs; none is looked up."""

    rented: bool | None = None  # None: as the transport preference says, else their own
    fuel_price_per_litre: Money | None = None
    rental_price_per_day: Money | None = None  # for one motorbike

    @model_validator(mode="after")
    def _prices_are_not_zero(self) -> Self:
        for price in (self.fuel_price_per_litre, self.rental_price_per_day):
            if price is not None and price.amount <= 0:
                raise ValueError("a price must be above zero")
        return self


class TripRequirements(Contract):
    origin: ShortText
    destination: ShortText
    start_date: date
    duration_days: int = Field(ge=1, le=MAX_DURATION_DAYS)
    guest_count: int = Field(ge=1, le=MAX_GUESTS)
    budget_per_person: BudgetPerPerson | None = None
    transport_preference: ShortText | None = None
    accommodation: AccommodationPreference | None = None
    motorbike: Motorbike | None = None
    # Local clock times. departure_time is when the group leaves the origin, or, for a flight or a
    # train, when it arrives. return_time is when it leaves the destination.
    departure_time: time | None = None
    return_time: time | None = None

    @field_validator("departure_time", "return_time")
    @classmethod
    def _local_time(cls, value: time | None) -> time | None:
        if value is not None and value.tzinfo is not None:
            raise ValueError("give a local time without a time zone")
        return value

    @field_validator("start_date")
    @classmethod
    def _not_in_past(cls, value: date, info: ValidationInfo) -> date:
        today = (info.context or {}).get("today")
        if today is not None and value < today:
            raise ValueError("start date is in the past")
        return value

    @classmethod
    def for_new_trip(cls, data: dict[str, Any], *, today: date) -> Self:
        """Validate user input. Stored trips skip the past-date check, as they do age."""
        return cls.model_validate(data, context={"today": today})

    @property
    def end_date(self) -> date:
        return self.start_date + timedelta(days=self.duration_days - 1)

    @property
    def nights(self) -> int:
        return self.duration_days - 1
