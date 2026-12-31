"""The organizer's times decide what can be planned on the first and last day."""

from datetime import UTC, date, datetime, time
from typing import Any

import pytest
from pydantic import ValidationError

from travelmind.agents.itinerary import arrival_time, day_window
from travelmind.contracts import Source, SourceType, TripRequirements
from travelmind.orchestration.replan import Action, Decision, needs_new_days
from travelmind.tools.maps import Route

ROAD = Route(
    distance_km=100.0,
    duration_minutes=150,
    source=Source(
        id="road",
        type=SourceType.PROVIDER,
        title="Test map",
        url="https://example.com/map",
        retrieved_at=datetime(2030, 1, 1, tzinfo=UTC),
    ),
)


def trip(days: int = 2, **fields: Any) -> TripRequirements:
    return TripRequirements(
        origin="A",
        destination="B",
        start_date=date(2030, 1, 5),
        duration_days=days,
        guest_count=2,
        **fields,
    )


def test_without_times_the_old_assumptions_apply() -> None:
    assert arrival_time(trip(), ROAD) is None
    assert day_window(1, trip()) == (time(12), time(21))
    assert day_window(2, trip()) == (time(8), time(15))
    assert day_window(1, trip(days=1)) == (time(12), time(21))


def test_arrival_is_estimated_from_the_road() -> None:
    # 150 min by car, plus 30% and 10 min, is 205 min after 06:00, rounded up to 5.
    assert arrival_time(trip(departure_time=time(6)), ROAD) == time(9, 25)
    assert arrival_time(trip(departure_time=time(22)), ROAD) == time(23, 59)


@pytest.mark.parametrize("wish", ["máy bay", "tàu hỏa", "by train"])
def test_for_a_flight_or_train_the_time_is_the_arrival(wish: str) -> None:
    wanted = trip(departure_time=time(10), transport_preference=wish)
    assert arrival_time(wanted, ROAD) == time(10)


def test_without_a_road_the_departure_time_cannot_tell() -> None:
    assert arrival_time(trip(departure_time=time(6)), None) is None


def test_times_set_the_first_and_last_day() -> None:
    wanted = trip(departure_time=time(6), return_time=time(17, 30))
    assert day_window(1, wanted, time(9, 25)) == (time(9, 25), time(21))
    assert day_window(2, wanted) == (time(8), time(17, 30))
    assert day_window(1, wanted, time(5))[0] == time(8)  # nothing is planned before the day starts
    assert day_window(1, trip(days=1, return_time=time(18))) == (time(12), time(18))


def test_a_time_with_a_zone_is_refused() -> None:
    with pytest.raises(ValidationError):
        trip(departure_time="06:00Z")


def test_a_new_time_plans_the_days_again() -> None:
    assert needs_new_days(trip(), trip(return_time=time(18)))
    assert needs_new_days(
        trip(departure_time=time(6)),
        trip(departure_time=time(6), transport_preference="máy bay"),
    )
    assert not needs_new_days(trip(), trip(transport_preference="máy bay"))


def test_entering_a_time_alone_is_a_change() -> None:
    assert Decision(action=Action.CHANGE, return_time=time(18)).return_time == time(18)
    with pytest.raises(ValidationError):
        Decision(action=Action.APPROVE, return_time=time(18))
