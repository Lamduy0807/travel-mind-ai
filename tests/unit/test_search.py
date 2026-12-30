import asyncio
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import httpx2
import pytest

from tests.unit.test_llm import Server, client, failure
from travelmind.tools import ClaudeWebSearch, SearchError, SearchResult

NOW = datetime(2026, 12, 1, tzinfo=UTC)
URL = "https://example.com/da-lat"


def citation(url: str = URL, quote: str = "Sample passage.", title: str | None = "Page") -> Any:
    return {
        "type": "web_search_result_location",
        "url": url,
        "title": title,
        "cited_text": quote,
        "encrypted_index": "x",
    }


def text(body: str, *citations: Any) -> dict[str, Any]:
    return {"type": "text", "text": body, "citations": list(citations) or None}


def results(*urls: str, page_age: str | None = "April 30, 2026") -> dict[str, Any]:
    found = [
        {"type": "web_search_result", "url": url, "title": "Page", "page_age": page_age,
         "encrypted_content": "x"}
        for url in urls
    ]  # fmt: skip
    return {"type": "web_search_tool_result", "tool_use_id": "t1", "content": found}


def response(*blocks: Any, stop: str = "end_turn", searches: int = 1) -> httpx2.Response:
    body = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        "content": list(blocks),
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {
            "input_tokens": 1000,
            "output_tokens": 100,
            "server_tool_use": {"web_search_requests": searches, "web_fetch_requests": 0},
        },
    }
    return httpx2.Response(200, json=body)


def search(server: Server, query: str = "Da Lat", **options: Any) -> SearchResult:
    provider = ClaudeWebSearch(client(server, model="claude-haiku-5-5"), clock=lambda: NOW)
    return asyncio.run(provider.search(query, **options))


def test_keeps_cited_statements_with_their_sources() -> None:
    server = Server(
        response(results(URL), text("Here is what I found.\n"), text("Claim one.", citation()))
    )

    result = search(server)

    assert [(f.claim, f.quote, f.source_id) for f in result.findings] == [
        ("Claim one.", "Sample passage.", "s1")
    ]  # the uncited sentence is dropped
    source = result.sources[0]
    assert (str(source.url), source.retrieved_at, source.published_on) == (
        URL,
        NOW,
        date(2026, 4, 30),
    )
    assert result.warnings == ()
    assert result.searches == 1
    assert result.cost_usd == Decimal("0.01015")  # one search plus tokens
    tool = server.bodies[0]["tools"][0]
    assert (tool["name"], tool["max_uses"], tool["allowed_callers"]) == (
        "web_search",
        2,
        ["direct"],
    )


def test_claim_keeps_the_subject_written_before_the_citation() -> None:
    blocks = [
        text("Intro.\n- **Lake A** is "),
        text("free to visit.", citation()),
        text("\n- Hill B is "),
        text("5 km away.", citation()),
    ]

    result = search(Server(response(*blocks)))

    assert [f.claim for f in result.findings] == [
        "Lake A is free to visit.",
        "Hill B is 5 km away.",
    ]


def test_same_page_is_one_source() -> None:
    result = search(Server(response(text("A.", citation()), text("B.", citation()))))

    assert len(result.sources) == 1
    assert [f.source_id for f in result.findings] == ["s1", "s1"]


def test_unusable_citations_are_ignored() -> None:
    blocks = text("A.", citation(url="javascript:alert(1)"), citation(quote=""), citation())

    result = search(Server(response(blocks)))

    assert len(result.findings) == 1
    assert "ignored 2 citation(s)" in result.warnings[0]


def test_missing_title_and_vague_age() -> None:
    result = search(
        Server(response(results(URL, page_age="3 days ago"), text("A.", citation(title=None))))
    )

    assert result.sources[0].title == URL
    assert result.sources[0].published_on is None


def test_tool_error_gives_a_warning_not_invented_results() -> None:
    error = {"type": "web_search_tool_result_error", "error_code": "unavailable"}
    block = {"type": "web_search_tool_result", "tool_use_id": "t1", "content": error}

    result = search(Server(response(block, text("From memory."), searches=0)))

    assert result.findings == ()
    assert result.warnings == ("search failed: unavailable", "no sourced information was found")


def test_hitting_our_own_search_limit_is_not_a_failure() -> None:
    error = {"type": "web_search_tool_result_error", "error_code": "max_uses_exceeded"}
    block = {"type": "web_search_tool_result", "tool_use_id": "t2", "content": error}

    result = search(Server(response(results(URL), text("A.", citation()), block)))

    assert len(result.findings) == 1
    assert result.warnings == ()


def test_continues_a_paused_turn_and_adds_up_cost() -> None:
    server = Server(response(results(URL), stop="pause_turn"), response(text("A.", citation())))

    result = search(server)

    assert [m["role"] for m in server.bodies[1]["messages"]] == ["user", "assistant"]
    assert len(result.findings) == 1
    assert result.searches == 2
    assert result.cost_usd == Decimal("0.02030")


def test_stops_after_too_many_pauses() -> None:
    server = Server(*[response(stop="pause_turn") for _ in range(3)])

    with pytest.raises(SearchError, match="pause_turn"):
        search(server)

    assert server.responses == []


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        (httpx2.ReadTimeout("slow"), "timed out"),
        (failure(500), "HTTP 500"),
        (response(stop="refusal"), "refusal"),
    ],
)
def test_failures_are_reported(reply: httpx2.Response | Exception, expected: str) -> None:
    with pytest.raises(SearchError, match=expected):
        search(Server(reply))


@pytest.mark.parametrize(("query", "limit"), [(" ", 2), ("x" * 301, 2), ("ok", 0), ("ok", 9)])
def test_rejects_bad_requests_before_calling(query: str, limit: int) -> None:
    server = Server()

    with pytest.raises(SearchError):
        search(server, query, max_searches=limit)

    assert server.bodies == []
