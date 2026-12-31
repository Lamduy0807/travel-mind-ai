"""Riding there: no fare is searched for, and fuel and rent come from the organizer's prices."""

import asyncio
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from travelmind.agents.transport import TransportAgent
from travelmind.budget import Category, calculate_budget
from travelmind.contracts import (
    AgentStatus,
    FactStatus,
    Money,
    Motorbike,
    Source,
    SourceType,
    TripRequirements,
)
from travelmind.llm import FakeLLMClient
from travelmind.motorbike import by_motorbike, motorbike_costs
from travelmind.orchestration.replan import Action, Decision, agents_to_rerun
from travelmind.tools.maps import Place, Route

SOURCE = Source(
    id="road",
    type=SourceType.PROVIDER,
    title="Test map",
    url="https://example.com/map",
    retrieved_at=datetime(2030, 1, 1, tzinfo=UTC),
)
ROAD = Route(distance_km=100.0, duration_minutes=150, source=SOURCE)


def trip(wish: str | None = "xe máy", guests: int = 3, **motorbike: Any) -> TripRequirements:
    return TripRequirements(
        origin="A",
        destination="B",
        start_date=date(2030, 1, 5),
        duration_days=2,
        guest_count=guests,
        transport_preference=wish,
        motorbike=Motorbike(**motorbike) if motorbike else None,
    )


def vnd(amount: int) -> Money:
    return Money(amount=Decimal(amount), currency="VND")


@pytest.mark.parametrize(
    ("wish", "expected"),
    [
        ("Xe máy", True),
        ("thuê xe máy", True),
        ("by motorbike", True),
        ("không đi xe máy", False),
        ("not by motorbike", False),
        ("xe khách", False),
        (None, False),
    ],
)
def test_recognises_a_motorbike_trip(wish: str | None, expected: bool) -> None:
    assert by_motorbike(trip(wish)) is expected


def test_fuel_is_worked_out_from_the_road_and_the_entered_price() -> None:
    # 3 people take 2 motorbikes; 200 km there and back at 2.5 L/100 km is 5 L each.
    (fuel,) = motorbike_costs(trip(fuel_price_per_litre=vnd(20_000)), ROAD)
    assert fuel.amount == vnd(200_000)
    assert fuel.status is FactStatus.ESTIMATED
    assert fuel.source_ids == ("user", "road")


@pytest.mark.parametrize(
    ("wanted", "road"), [(trip(), ROAD), (trip(fuel_price_per_litre=vnd(20_000)), None)]
)
def test_fuel_without_a_price_or_a_distance_stays_missing(
    wanted: TripRequirements, road: Route | None
) -> None:
    (fuel,) = motorbike_costs(wanted, road)
    assert fuel.amount is None
    assert fuel.status is FactStatus.MISSING


def test_rented_motorbikes_add_rent_for_each_day() -> None:
    wanted = trip(rented=True, rental_price_per_day=vnd(120_000))
    report = calculate_budget(wanted, motorbike_costs(wanted, ROAD))
    assert report.by_category[Category.TRANSPORT] == 480_000  # 2 motorbikes, 2 days
    assert any("fuel" in name for name in report.missing)


def test_said_to_be_rented_without_a_rent_price_is_missing() -> None:
    _, rent = motorbike_costs(trip("thuê xe máy"), ROAD)
    assert rent.amount is None
    assert len(motorbike_costs(trip("thuê xe máy", rented=False), ROAD)) == 1


def test_a_price_of_zero_is_refused() -> None:
    with pytest.raises(ValidationError):
        Motorbike(fuel_price_per_litre=vnd(0))


class Maps:
    async def find_place(self, query: str, *, country: str | None = "vn") -> Place | None:
        return Place(name=query, address=query, latitude=10, longitude=107, source=SOURCE)

    async def route(self, start: Place, end: Place) -> Route | None:
        return ROAD


class NoSearch:
    async def search(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("no fare is searched for on a motorbike trip")


def test_the_agent_searches_for_no_fare_and_warns_about_the_road() -> None:
    llm = FakeLLMClient([])
    result = asyncio.run(TransportAgent(llm, NoSearch(), Maps()).run(trip()))
    assert result.status is AgentStatus.SUCCESS
    assert result.data is not None
    assert result.data.options == ()
    assert result.data.road == ROAD
    assert any("expressways" in warning for warning in result.warnings)


def test_changing_how_the_group_travels_looks_at_transport_again() -> None:
    assert agents_to_rerun(trip("xe khách"), trip("xe máy")) == ["transport"]
    assert agents_to_rerun(trip(), trip(fuel_price_per_litre=vnd(20_000))) == []


def test_entering_prices_alone_is_a_change() -> None:
    prices = Motorbike(fuel_price_per_litre=vnd(20_000))
    assert Decision(action=Action.CHANGE, motorbike=prices).motorbike == prices
    with pytest.raises(ValidationError):
        Decision(action=Action.APPROVE, motorbike=prices)
