import asyncio
from datetime import UTC, date, datetime
from typing import Any

import pytest

from travelmind.agents import ResearchAgent, ResearchData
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

TRIP = TripRequirements(
    origin="Secret Origin",
    destination="Da Lat",
    start_date=date(2027, 1, 15),
    duration_days=4,
    guest_count=5,
)
QUOTE = "Lake A is free to visit and opens at 7:00."


def found(url: str, quote: str = QUOTE, kind: SourceType = SourceType.THIRD_PARTY) -> SearchResult:
    source = Source(
        id="s1",
        type=kind,
        title="Guide to Hill B",
        url=url,
        retrieved_at=datetime(2026, 12, 1, tzinfo=UTC),
    )
    return SearchResult(query="q", findings=(Finding("claim", quote, "s1"),), sources=(source,))


class FakeSearch:
    def __init__(self, *outcomes: SearchResult | Exception) -> None:
        self.outcomes = list(outcomes)
        self.requests: list[tuple[str, int]] = []

    async def search(self, query: str, *, max_searches: int = 2) -> SearchResult:
        self.requests.append((query, max_searches))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def pick(**changes: Any) -> dict[str, Any]:
    return {
        "finding_id": "f1",
        "subject": "Lake A",
        "attribute": "price",
        "evidence": "free to visit",
    } | changes


def run(
    *picks: dict[str, Any], search: FakeSearch | None = None, llm: FakeLLMClient | None = None
) -> AgentResult[ResearchData]:
    search = search or FakeSearch(
        found("https://example.com/a"), found("https://example.com/b", "Hill B is 5 km away.")
    )
    llm = llm or FakeLLMClient([{"selections": list(picks)}])
    return asyncio.run(ResearchAgent(llm, search).run(TRIP, language="en"))


def test_every_fact_links_to_a_source() -> None:
    result = run(pick(), pick(finding_id="f2", subject="Hill B", attribute="location",
                             evidence="5 km away"))  # fmt: skip

    assert result.status is AgentStatus.SUCCESS
    assert [(f.subject, f.value, f.source_ids) for f in result.facts] == [
        ("Lake A", "free to visit", ("s1",)),
        ("Hill B", "5 km away", ("s2",)),
    ]
    assert [str(s.url) for s in result.sources] == [
        "https://example.com/a",
        "https://example.com/b",
    ]
    assert {f.status for f in result.facts} == {FactStatus.ESTIMATED}


@pytest.mark.parametrize(
    "bad",
    [
        {"evidence": "costs 50,000 VND"},  # not in the quote
        {"evidence": "free to visit at night"},  # words added
        {"subject": "Waterfall C"},  # quote is not about it
        {"finding_id": "f9"},  # no such finding
        {"evidence": " "},
        {"attribute": "price", "evidence": "Lake A"},  # no amount in a price
        {"attribute": "opening_hours", "evidence": "free to visit"},  # no time
    ],
)
def test_unsupported_facts_are_rejected(bad: dict[str, Any]) -> None:
    result = run(pick(), pick(**bad))

    assert len(result.facts) == 1
    assert result.data is not None
    assert result.data.rejected_facts == 1
    assert any("rejected 1" in w for w in result.warnings)


def test_subject_may_come_from_the_page_title() -> None:
    result = run(pick(subject="Hill B", attribute="opening_hours", evidence="opens at 7:00"))

    assert len(result.facts) == 1


def test_formatting_marks_are_removed_from_values() -> None:
    search = FakeSearch(found("https://example.com/a", "Lake A is **5 km** long."),
                        SearchError("x"))  # fmt: skip

    result = run(pick(attribute="location", evidence="**5 km** long"), search=search)

    assert result.facts[0].value == "5 km long"


def test_official_source_is_verified_and_duplicates_are_dropped() -> None:
    url = "https://example.com/a"
    search = FakeSearch(found(url, kind=SourceType.OFFICIAL), found(url, kind=SourceType.OFFICIAL))

    result = run(pick(), pick(finding_id="f2"), search=search)

    assert len(result.facts) == 1
    assert len(result.sources) == 1
    assert result.facts[0].status is FactStatus.VERIFIED


def test_calls_are_limited_and_send_no_trip_details() -> None:
    search = FakeSearch(found("https://example.com/a"), found("https://example.com/b"))

    run(pick(), search=search)

    assert [limit for _, limit in search.requests] == [1, 1]
    queries = " ".join(query for query, _ in search.requests)
    assert "Da Lat" in queries
    assert "Secret Origin" not in queries


def test_one_failed_search_gives_a_partial_result() -> None:
    search = FakeSearch(SearchError("down"), found("https://example.com/a"))

    result = run(pick(), search=search)

    assert result.status is AgentStatus.PARTIAL
    assert "search failed: down" in result.warnings


def test_all_searches_failing_skips_the_model() -> None:
    llm = FakeLLMClient()

    result = run(search=FakeSearch(SearchError("a"), SearchError("b")), llm=llm)

    assert result.status is AgentStatus.FAILED
    assert result.facts == ()
    assert llm.requests == []


def test_model_failure_is_reported() -> None:
    result = run(llm=FakeLLMClient([LLMError("down")]))

    assert result.status is AgentStatus.FAILED
    assert any("down" in w for w in result.warnings)
