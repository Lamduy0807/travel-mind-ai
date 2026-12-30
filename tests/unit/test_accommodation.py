"""Accommodation agent with a fake model and search. No network is used."""

import asyncio
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from travelmind.agents.accommodation import (
    AccommodationAgent,
    AccommodationData,
    Fit,
    UserStay,
    read_bedrooms,
)
from travelmind.contracts import (
    AccommodationPreference,
    AccommodationType,
    AgentResult,
    AgentStatus,
    FactStatus,
    Money,
    Source,
    SourceType,
    TripRequirements,
)
from travelmind.llm import FakeLLMClient, LLMError
from travelmind.tools import Finding, SearchError, SearchResult

TRIP = TripRequirements(
    origin="TP.HCM",
    destination="Đà Lạt",
    start_date=date(2027, 1, 15),
    duration_days=4,
    guest_count=5,
    accommodation=AccommodationPreference(type=AccommodationType.ENTIRE_HOME, minimum_bedrooms=3),
)
QUOTE = "Villa Thử Đà Lạt có 3 phòng ngủ, giá 2.500.000đ/đêm."


class Search:
    def __init__(self, quote: str = QUOTE, *, error: bool = False) -> None:
        self.quote = quote
        self.error = error
        self.queries: list[str] = []

    async def search(self, query: str, *, max_searches: int = 2) -> SearchResult:
        self.queries.append(query)
        if self.error:
            raise SearchError("unavailable")
        if len(self.queries) > 1:
            return SearchResult(query=query, findings=(), sources=())
        source = Source(
            id="s1",
            type=SourceType.THIRD_PARTY,
            title="A stay page",
            url="https://example.com/stays",
            retrieved_at=datetime(2026, 12, 1, tzinfo=UTC),
        )
        finding = Finding(claim=self.quote, quote=self.quote, source_id="s1")
        return SearchResult(query=query, findings=(finding,), sources=(source,))


def pick(**changes: Any) -> dict[str, Any]:
    chosen = {
        "finding_id": "f1",
        "name": "Villa Thử",
        "bedroom_evidence": "3 phòng ngủ",
        "price_evidence": "giá 2.500.000đ/đêm",
    } | changes
    return {"selections": [chosen]}


def run(
    answer: Any = None,
    search: Search | None = None,
    stays: tuple[UserStay, ...] = (),
    trip: TripRequirements = TRIP,
) -> AgentResult[AccommodationData]:
    llm = FakeLLMClient([] if answer is None else [answer])
    agent = AccommodationAgent(llm, search or Search())
    return asyncio.run(agent.run(trip, user_stays=stays))


def vnd(amount: int) -> Money:
    return Money(amount=Decimal(amount), currency="VND")


@pytest.mark.parametrize(
    ("passage", "expected"),
    [
        ("3 phòng ngủ", 3),
        ("villa 4PN", 4),
        ("2 bedrooms", 2),
        ("từ 2 đến 5 phòng ngủ", 2),
        ("3-4PN", 3),
        ("khách sạn 40 phòng", None),
        ("3 phòng tắm", None),
    ],
)
def test_reads_bedrooms_cautiously(passage: str, expected: int | None) -> None:
    assert read_bedrooms(passage) == expected


@pytest.mark.parametrize(
    ("bedrooms", "fit"), [(2, Fit.REJECTED), (3, Fit.SUITABLE), (None, Fit.UNCONFIRMED)]
)
def test_stays_with_too_few_bedrooms_are_rejected(bedrooms: int | None, fit: Fit) -> None:
    listed = UserStay(name="Mine", bedrooms=bedrooms, price_per_night=vnd(1_000_000))

    result = run(search=Search(error=True), stays=(listed,))

    assert result.data is not None
    [stay] = result.data.stays
    assert stay.fit is fit
    assert stay.status is FactStatus.USER_PROVIDED
    assert (stay.reason is None) is (fit is Fit.SUITABLE)


def test_a_listing_for_too_few_guests_is_rejected() -> None:
    listed = UserStay(name="Small", bedrooms=3, max_guests=4)

    result = run(search=Search(error=True), stays=(listed,))

    assert result.data is not None
    assert result.data.stays[0].fit is Fit.REJECTED


def test_a_quoted_stay_is_suitable_with_an_estimated_price() -> None:
    result = run(pick())

    assert result.status is AgentStatus.SUCCESS
    assert result.data is not None
    [stay] = result.data.with_fit(Fit.SUITABLE)
    assert (stay.bedrooms, stay.price_low, stay.status) == (3, vnd(2_500_000), FactStatus.ESTIMATED)
    assert any("not checked" in w for w in result.warnings)


def test_a_web_stay_with_two_bedrooms_is_rejected() -> None:
    quote = QUOTE.replace("3 phòng", "2 phòng")

    result = run(pick(bedroom_evidence="2 phòng ngủ"), search=Search(quote))

    assert result.status is AgentStatus.PARTIAL
    assert result.data is not None
    assert result.data.stays[0].fit is Fit.REJECTED


def test_invented_numbers_are_dropped() -> None:
    result = run(pick(bedroom_evidence="5 phòng ngủ", price_evidence="giá 900.000đ/đêm"))

    assert result.data is not None
    [stay] = result.data.stays
    assert (stay.bedrooms, stay.price_low, stay.fit) == (None, None, Fit.UNCONFIRMED)


@pytest.mark.parametrize(
    "price",
    [
        "giá 500.000đ/phòng/đêm",
        "giá 300.000đ/người/đêm",
        "giá 2.500.000đ",
        "giá 1 đêm/1 phòng 500k",
    ],
)
def test_only_a_nightly_price_for_the_whole_place_counts(price: str) -> None:
    quote = f"Villa Thử Đà Lạt có 3 phòng ngủ, {price}."

    result = run(pick(price_evidence=price), search=Search(quote))

    assert result.data is not None
    assert result.data.stays[0].price_low is None
    assert result.data.stays[0].status is FactStatus.MISSING


@pytest.mark.parametrize(
    ("changes", "quote"),
    [
        ({"name": "Villa Bịa"}, QUOTE),
        ({}, QUOTE.replace("Đà Lạt", "Vũng Tàu")),
        ({"finding_id": "f9"}, QUOTE),
    ],
)
def test_unsupported_listings_are_ignored(changes: dict[str, str], quote: str) -> None:
    result = run(pick(**changes), search=Search(quote))

    assert result.data is not None
    assert result.data.stays == ()
    assert result.data.rejected_listings == 1


@pytest.mark.parametrize(
    ("answer", "search"), [(None, Search(error=True)), (LLMError("bad reply"), Search())]
)
def test_search_failure_is_reported(answer: Any, search: Search) -> None:
    result = run(answer, search=search)

    assert result.status is AgentStatus.FAILED
    assert result.warnings


def test_a_day_trip_needs_no_stay_and_makes_no_calls() -> None:
    search = Search()

    result = run(search=search, trip=TRIP.model_copy(update={"duration_days": 1}))

    assert result.status is AgentStatus.SUCCESS
    assert search.queries == []


def test_only_destination_kind_and_bedrooms_are_searched() -> None:
    search = Search()

    run(pick(), search=search)

    assert all("Đà Lạt" in q and "3 phòng ngủ" in q for q in search.queries)
    assert not any("HCM" in q or "2027" in q for q in search.queries)
