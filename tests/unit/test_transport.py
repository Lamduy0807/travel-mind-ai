"""Transport agent with a fake model, search and map. No network is used."""

import asyncio
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from travelmind.agents.text import read_prices
from travelmind.agents.transport import Mode, TransportAgent, TransportData, UserFare
from travelmind.contracts import (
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
from travelmind.tools.http import ProviderError
from travelmind.tools.maps import Place, Route

NOW = datetime(2026, 12, 1, tzinfo=UTC)
TRIP = TripRequirements(
    origin="TP.HCM",
    destination="Đà Lạt",
    start_date=date(2027, 1, 15),
    duration_days=4,
    guest_count=5,
)
QUOTE = "Vé xe Nhà xe Thử từ Sài Gòn đi Đà Lạt giá 250.000 - 350.000đ."


class Search:
    def __init__(self, *quotes: str, error: bool = False) -> None:
        self.quotes = quotes
        self.error = error
        self.queries: list[str] = []

    async def search(self, query: str, *, max_searches: int = 2) -> SearchResult:
        self.queries.append(query)
        if self.error:
            raise SearchError("unavailable")
        source = Source(
            id="s1",
            type=SourceType.THIRD_PARTY,
            title="A travel page",
            url="https://example.com/fares",
            retrieved_at=NOW,
        )
        findings = tuple(Finding(claim=q, quote=q, source_id="s1") for q in self.quotes)
        if len(self.queries) > 1:
            return SearchResult(query=query, findings=(), sources=())
        return SearchResult(query=query, findings=findings, sources=(source,))


class Maps:
    def __init__(self, *, fails: bool = False) -> None:
        self.fails = fails

    async def find_place(self, query: str, *, country: str | None = "vn") -> Place | None:
        if self.fails:
            raise ProviderError("maps are down")
        return Place(name=query, address=query, latitude=1, longitude=2, source=_map_source("p"))

    async def route(self, start: Place, end: Place) -> Route | None:
        return Route(distance_km=300, duration_minutes=360, source=_map_source("osm-route"))


def _map_source(source_id: str) -> Source:
    return Source(
        id=source_id,
        type=SourceType.PROVIDER,
        title="Test map",
        url="https://example.com/map",
        retrieved_at=NOW,
    )


def pick(**changes: Any) -> dict[str, Any]:
    chosen = {
        "finding_id": "f1",
        "mode": "bus",
        "operator": "Nhà xe Thử",
        "price_evidence": "giá 250.000 - 350.000đ",
    } | changes
    return {"selections": [chosen]}


def run(
    answer: Any = None,
    search: Search | None = None,
    maps: Maps | None = None,
    fares: tuple[UserFare, ...] = (),
) -> AgentResult[TransportData]:
    llm = FakeLLMClient([] if answer is None else [answer])
    agent = TransportAgent(llm, search or Search(QUOTE), maps or Maps())
    return asyncio.run(agent.run(TRIP, user_fares=fares))


@pytest.mark.parametrize(
    ("passage", "expected"),
    [
        ("giá 250.000 - 350.000đ", (250_000, 350_000)),
        ("từ 200k đến 320k", (200_000, 320_000)),
        ("200 - 350 nghìn đồng", (200_000, 350_000)),
        ("vé 1,2 triệu", (1_200_000, 1_200_000)),
        ("only 290,000 VND", (290_000, 290_000)),
        ("1.200k một lượt", (1_200_000, 1_200_000)),
        ("đi 300 km mất 6 giờ", None),
        ("phụ thu 5.000đ", None),
        ("từ $12", None),
        ("giá 1tr2", None),
    ],
)
def test_reads_vnd_prices(passage: str, expected: tuple[int, int] | None) -> None:
    assert read_prices(passage, minimum=10_000, maximum=20_000_000) == expected


def test_a_quoted_fare_is_an_estimate_with_its_source() -> None:
    result = run(pick())

    assert result.status is AgentStatus.SUCCESS
    assert result.data is not None
    [option] = result.data.options
    assert option.operator == "Nhà xe Thử"
    assert option.price_low == Money(amount=Decimal(250_000), currency="VND")
    assert option.price_high == Money(amount=Decimal(350_000), currency="VND")
    assert option.status is FactStatus.ESTIMATED
    assert option.quote == QUOTE
    assert result.data.road is not None
    assert {s.id for s in result.sources} == {"s1", "osm-route"}


def test_a_price_the_page_does_not_state_is_dropped() -> None:
    result = run(pick(price_evidence="giá 100.000đ", operator="Made Up Lines"))

    assert result.status is AgentStatus.PARTIAL
    assert result.data is not None
    [option] = result.data.options
    assert (option.price_low, option.operator) == (None, None)
    assert option.status is FactStatus.MISSING
    assert any("not verified" in w for w in result.warnings)


@pytest.mark.parametrize(
    ("quote", "changes"),
    [
        ("Vé xe từ Sài Gòn đi Nha Trang giá 250.000 - 350.000đ.", {}),
        ("Vé xe từ Hà Nội đi Đà Lạt giá 250.000 - 350.000đ.", {}),
        (QUOTE, {"mode": "flight"}),
        (QUOTE, {"finding_id": "f9"}),
    ],
)
def test_unsupported_options_are_rejected(quote: str, changes: dict[str, str]) -> None:
    result = run(pick(**changes), search=Search(quote))

    assert result.data is not None
    assert result.data.options == ()
    assert result.data.rejected_options == 1


def test_user_fares_are_labelled_as_theirs() -> None:
    fare = UserFare(
        mode=Mode.BUS, label="My bus", price_per_person=Money(amount=Decimal(1), currency="VND")
    )

    result = run(search=Search(error=True), fares=(fare,))

    assert result.data is not None
    [option] = result.data.options
    assert option.status is FactStatus.USER_PROVIDED
    assert option.source_ids == ("user",)
    assert result.status is AgentStatus.PARTIAL


@pytest.mark.parametrize(
    ("answer", "search"), [(None, Search(error=True)), (LLMError("bad reply"), Search(QUOTE))]
)
def test_failures_keep_the_road_information(answer: Any, search: Search) -> None:
    result = run(answer, search=search)

    assert result.status is AgentStatus.PARTIAL
    assert result.data is not None
    assert result.data.options == ()
    assert result.data.road is not None


def test_nothing_at_all_is_a_failure() -> None:
    result = run(search=Search(error=True), maps=Maps(fails=True))

    assert result.status is AgentStatus.FAILED
    assert any("maps are down" in w for w in result.warnings)


def test_only_place_names_are_searched() -> None:
    search = Search(QUOTE)

    run(pick(), search=search)

    assert all("TP.HCM" in q and "Đà Lạt" in q and "2027" not in q for q in search.queries)
