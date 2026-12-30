from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from travelmind.contracts import AgentResult, Fact, FactStatus, Money, Source, SourceType


class Summary(BaseModel):
    text: str


def web_source(**changes: Any) -> Source:
    data: dict[str, Any] = {
        "id": "s1",
        "type": "third_party",
        "title": "Example page",
        "url": "https://example.com/page",
        "retrieved_at": "2026-12-01T10:00:00+07:00",
    }
    return Source.model_validate(data | changes)


def fact(**changes: Any) -> Fact:
    data: dict[str, Any] = {
        "subject": "Example stay",
        "attribute": "price per night",
        "value": {"amount": 1000, "currency": "VND"},
        "status": "verified",
        "source_ids": ["s1"],
    }
    return Fact.model_validate(data | changes)


def result(**changes: Any) -> AgentResult[Summary]:
    data: dict[str, Any] = {
        "agent_name": "research",
        "status": "success",
        "data": Summary(text="ok"),
        "facts": [fact()],
        "sources": [web_source()],
        "execution_time_ms": 5,
    }
    return AgentResult[Summary].model_validate(data | changes)


def test_retrieval_time_is_stored_in_utc() -> None:
    assert web_source().retrieved_at == datetime(2026, 12, 1, 3, 0, tzinfo=UTC)
    assert web_source().retrieved_at.utcoffset() == datetime.now(UTC).utcoffset()


@pytest.mark.parametrize(
    "changes",
    [{"url": None}, {"url": "not a url"}, {"retrieved_at": "2026-12-01T10:00:00"}],
)
def test_rejects_bad_source(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        web_source(**changes)


def test_user_source_needs_no_url() -> None:
    assert web_source(type=SourceType.USER, url=None).url is None


def test_missing_price_is_null() -> None:
    missing = fact(value=None, status="missing", source_ids=[])

    assert missing.value is None
    assert missing.status is FactStatus.MISSING


def test_money_and_text_values() -> None:
    assert isinstance(fact().value, Money)
    assert fact(value="Open daily").value == "Open daily"


@pytest.mark.parametrize(
    "changes",
    [
        {"source_ids": []},
        {"value": None},
        {"status": "missing"},
        {"status": "estimated", "source_ids": []},
        {"value": {"amount": -1, "currency": "VND"}},
    ],
)
def test_rejects_unsupported_fact(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        fact(**changes)


def test_accepts_supported_result() -> None:
    assert result().data == Summary(text="ok")


@pytest.mark.parametrize(
    "changes",
    [
        {"sources": []},
        {"sources": [web_source(), web_source()]},
        {"sources": [web_source(type="user")]},
        {"data": None},
        {"status": "partial"},
        {"status": "failed"},
        {"status": "needs_input"},
        {"execution_time_ms": -1},
    ],
)
def test_rejects_inconsistent_result(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        result(**changes)
