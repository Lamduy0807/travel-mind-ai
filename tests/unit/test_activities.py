"""Activity agent with a fake model, search and map. No network is used."""

import asyncio
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any

import pytest

from travelmind.agents.activities import (
    FEE_UNKNOWN,
    HOURS_UNKNOWN,
    ActivityAgent,
    ActivityData,
    map_queries,
    read_fee,
    read_hours,
)
from travelmind.contracts import (
    AgentResult,
    AgentStatus,
    FactStatus,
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
HOURS = "Vườn Thử Đà Lạt mở cửa 7h - 17h30 mỗi ngày."
FEE = "Vé vào Vườn Thử là 50.000 - 80.000đ."


def source(source_id: str, url: str) -> Source:
    return Source(
        id=source_id, type=SourceType.THIRD_PARTY, title="Đà Lạt guide", url=url, retrieved_at=NOW
    )


class Search:
    def __init__(self, *quotes: str, error: bool = False) -> None:
        self.quotes = quotes or (HOURS, FEE)
        self.error = error
        self.queries: list[str] = []

    async def search(self, query: str, *, max_searches: int = 2) -> SearchResult:
        self.queries.append(query)
        if self.error:
            raise SearchError("unavailable")
        number = len(self.queries)
        if number > len(self.quotes):
            return SearchResult(query=query, findings=(), sources=())
        quote = self.quotes[number - 1]
        page = source("s1", f"https://example.com/{number}")
        finding = Finding(claim=quote, quote=quote, source_id="s1")
        return SearchResult(query=query, findings=(finding,), sources=(page,))


class Maps:
    def __init__(self, *, latitude: float | None = 11.9, fails: bool = False) -> None:
        self.latitude = latitude
        self.fails = fails

    async def find_place(self, query: str, *, country: str | None = "vn") -> Place | None:
        if self.fails:
            raise ProviderError("maps are down")
        latitude = 11.9 if query == "Đà Lạt" else self.latitude
        if latitude is None:
            return None
        return Place(
            name=query,
            address=f"{query}, Lâm Đồng",
            latitude=latitude,
            longitude=108.4,
            source=source("osm-place", "https://example.com/map"),
        )

    async def route(self, start: Place, end: Place) -> Route | None:
        raise AssertionError("the activity agent has no need for routes")


def pick(finding: str, **changes: Any) -> dict[str, Any]:
    return {
        "finding_id": finding,
        "name": "Vườn Thử",
        "hours_evidence": None,
        "fee_evidence": None,
    } | changes


BOTH = {
    "selections": [
        pick("f1", hours_evidence="mở cửa 7h - 17h30"),
        pick("f2", fee_evidence="50.000 - 80.000đ"),
    ]
}


def run(
    answer: Any = None, search: Search | None = None, maps: Maps | None = None
) -> AgentResult[ActivityData]:
    llm = FakeLLMClient([] if answer is None else [answer])
    agent = ActivityAgent(llm, search or Search(), maps or Maps())
    return asyncio.run(agent.run(TRIP))


@pytest.mark.parametrize(
    ("passage", "expected"),
    [
        ("7h - 17h30", (time(7), time(17, 30))),
        ("từ 07:00 đến 17:00", (time(7), time(17))),
        ("8 giờ sáng - 5 giờ chiều", (time(8), time(17))),
        ("9am to 9pm", (time(9), time(21))),
        ("mở cửa đón khách từ 6h sáng đến 10h đêm", (time(6), time(22))),
        ("8 giờ sáng đến 11h khuya", (time(8), time(23))),
        # Midnight and the small hours are on the next day, so there is no daily range.
        ("6h sáng đến 12h đêm", None),
        ("18h đến 2h đêm", None),
        ("sáng 7h - 11h, chiều 13h - 17h", None),
        ("nhóm 3 - 5 người", None),
        ("17:00 - 02:00", None),
        ("mở cửa cả ngày", None),
    ],
)
def test_reads_one_daily_opening_range(passage: str, expected: tuple[time, time] | None) -> None:
    assert read_hours(passage) == expected


@pytest.mark.parametrize(
    ("passage", "expected"),
    [
        ("giá vé 50.000đ", (50_000, 50_000)),
        ("người lớn 100k, trẻ em 50k", (50_000, 100_000)),
        ("miễn phí vé vào cổng", (0, 0)),
        ("free entry", (0, 0)),
        ("gửi xe miễn phí", None),
        ("giá vé hợp lý", None),
    ],
)
def test_reads_entrance_fees(passage: str, expected: tuple[int, int] | None) -> None:
    assert read_fee(passage) == expected


def test_details_from_two_pages_keep_their_own_source() -> None:
    result = run(BOTH)

    assert result.status is AgentStatus.SUCCESS
    assert result.data is not None
    [activity] = result.data.activities
    assert activity.location is not None
    assert (activity.opens, activity.closes) == (time(7), time(17, 30))
    assert activity.fee_high is not None
    assert activity.fee_high.amount == Decimal(80_000)
    assert (activity.hours_source_id, activity.fee_source_id) == ("s1", "s2")
    assert activity.source_ids == ("s1", "s2")
    assert activity.flags == ()
    assert activity.location.source.id == "map-1"


def test_two_names_for_one_place_are_merged() -> None:
    long_name = "Khu du lịch Vườn Thử Đà Lạt"
    answer = {
        "selections": [
            pick("f1", name=long_name, hours_evidence="mở cửa 7h - 17h30"),
            pick("f2", fee_evidence="50.000 - 80.000đ"),
        ]
    }

    result = run(answer, search=Search(f"{long_name} mở cửa 7h - 17h30.", FEE))

    assert result.data is not None
    [activity] = result.data.activities
    assert activity.name == "Vườn Thử"
    assert activity.opens == time(7)
    assert activity.fee_low is not None


def test_unknown_hours_and_fee_are_flagged_not_guessed() -> None:
    result = run({"selections": [pick("f1", hours_evidence="mở 9h - 10h", fee_evidence="10.000đ")]})

    assert result.data is not None
    [activity] = result.data.activities
    assert (activity.opening_hours, activity.fee_low) == (None, None)
    assert activity.flags == (HOURS_UNKNOWN, FEE_UNKNOWN)
    assert any("opening hours" in w for w in result.warnings)
    missing = [f for f in result.facts if f.status is FactStatus.MISSING]
    assert {f.attribute for f in missing} == {"opening_hours", "entrance_fee_per_person"}


@pytest.mark.parametrize("maps", [Maps(latitude=None), Maps(latitude=21.0), Maps(fails=True)])
def test_an_activity_without_a_nearby_location_is_kept_apart(maps: Maps) -> None:
    result = run(BOTH, maps=maps)

    assert result.status is AgentStatus.PARTIAL
    assert result.data is not None
    assert result.data.activities == ()
    assert [a.name for a in result.data.unlocated] == ["Vườn Thử"]


@pytest.mark.parametrize(
    "changes", [{"name": "Thác Bịa"}, {"name": "Đà Lạt"}, {"finding_id": "f9"}]
)
def test_unsupported_listings_are_ignored(changes: dict[str, str]) -> None:
    result = run({"selections": [pick("f1") | changes]})

    assert result.status is AgentStatus.FAILED
    assert result.data is not None
    assert result.data.rejected_listings == 1


@pytest.mark.parametrize(
    ("answer", "search"), [(None, Search(error=True)), (LLMError("bad reply"), Search())]
)
def test_search_failure_is_reported(answer: Any, search: Search) -> None:
    result = run(answer, search=search)

    assert result.status is AgentStatus.FAILED
    assert result.warnings


def test_only_the_destination_is_searched() -> None:
    search = Search()

    run(BOTH, search=search)

    assert not any("HCM" in q or "2027" in q for q in search.queries)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Ngọn Hải Đăng Vũng Tàu", ["Ngọn Hải Đăng Vũng Tàu", "Ngọn Hải Đăng", "Hải Đăng"]),
        ("Khu du lịch Hồ Mây", ["Khu du lịch Hồ Mây", "Hồ Mây"]),
        ("Bạch Dinh", ["Bạch Dinh"]),
    ],
)
def test_the_map_is_asked_again_with_fewer_words(name: str, expected: list[str]) -> None:
    assert map_queries(name, "Vũng Tàu") == [f"{n}, Vũng Tàu" for n in expected]
