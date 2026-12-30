from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from travelmind.contracts import TripRequirements

TODAY = date(2026, 12, 1)


def da_lat(**changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "origin": "Ho Chi Minh City",
        "destination": "Da Lat",
        "start_date": "2027-01-15",
        "duration_days": 4,
        "guest_count": 5,
        "budget_per_person": {"minimum": 3_000_000, "maximum": 3_500_000, "currency": "VND"},
        "transport_preference": "Phuong Trang",
        "accommodation": {"type": "entire_home", "minimum_bedrooms": 3},
    }
    return data | changes


def test_accepts_reference_trip() -> None:
    trip = TripRequirements.for_new_trip(da_lat(), today=TODAY)

    assert trip.end_date == date(2027, 1, 18)
    assert trip.nights == 3
    assert trip.budget_per_person is not None
    assert trip.budget_per_person.maximum == Decimal(3_500_000)


def test_budget_and_preferences_are_optional() -> None:
    trip = TripRequirements.for_new_trip(
        da_lat(budget_per_person=None, transport_preference=None, accommodation=None),
        today=TODAY,
    )

    assert trip.budget_per_person is None


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"start_date": "2026-11-30"}, "start_date"),
        ({"start_date": "2027-02-30"}, "start_date"),
        ({"duration_days": 0}, "duration_days"),
        ({"duration_days": 31}, "duration_days"),
        ({"guest_count": 0}, "guest_count"),
        ({"guest_count": -2}, "guest_count"),
        ({"guest_count": 2.5}, "guest_count"),
        ({"guest_count": 31}, "guest_count"),
        ({"destination": "   "}, "destination"),
        ({"accommodation": {"minimum_bedrooms": 0}}, "accommodation"),
        ({"budget_per_person": {"maximum": 0, "currency": "VND"}}, "budget_per_person"),
        ({"budget_per_person": {"maximum": -1, "currency": "VND"}}, "budget_per_person"),
        ({"budget_per_person": {"maximum": "NaN", "currency": "VND"}}, "budget_per_person"),
        ({"budget_per_person": {"maximum": 100.5, "currency": "VND"}}, "budget_per_person"),
        ({"budget_per_person": {"maximum": 100, "currency": "dong"}}, "budget_per_person"),
        (
            {"budget_per_person": {"minimum": 4, "maximum": 3, "currency": "USD"}},
            "budget_per_person",
        ),
        ({"unknown_field": 1}, "unknown_field"),
    ],
)
def test_rejects_bad_input(changes: dict[str, Any], field: str) -> None:
    with pytest.raises(ValidationError) as error:
        TripRequirements.for_new_trip(da_lat(**changes), today=TODAY)

    assert error.value.errors()[0]["loc"][0] == field


@pytest.mark.parametrize("field", ["origin", "destination", "start_date", "guest_count"])
def test_rejects_missing_required_field(field: str) -> None:
    data = da_lat()
    del data[field]

    with pytest.raises(ValidationError):
        TripRequirements.for_new_trip(data, today=TODAY)


def test_trip_starting_today_is_allowed() -> None:
    TripRequirements.for_new_trip(da_lat(start_date="2026-12-01"), today=TODAY)


def test_stored_past_trip_can_still_be_loaded() -> None:
    TripRequirements.model_validate(da_lat(start_date="2020-01-01"))
