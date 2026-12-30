import asyncio
from datetime import date
from decimal import Decimal
from typing import Any

import anthropic
import pytest

from travelmind.extraction import TripDraft, extract_requirements, resolve
from travelmind.llm import FakeLLMClient

TODAY = date(2026, 12, 1)


def draft(**changes: Any) -> TripDraft:
    data: dict[str, Any] = dict.fromkeys(TripDraft.model_fields)
    data |= {
        "language": "vi",
        "origin": "TP.HCM",
        "destination": "Đà Lạt",
        "start_day": 15,
        "start_month": 1,
        "duration_days": 4,
        "duration_nights": 3,
        "guest_count": 5,
    }
    return TripDraft.model_validate(data | changes)


def test_schema_stays_within_the_api_limit() -> None:
    """The Claude API rejects a schema with more than 16 union-typed parameters."""

    def unions(node: object) -> int:
        if isinstance(node, dict):
            here = "anyOf" in node or isinstance(node.get("type"), list)
            return here + sum(unions(value) for value in node.values())
        if isinstance(node, list):
            return sum(unions(value) for value in node)
        return 0

    assert unions(anthropic.transform_schema(TripDraft)) <= 16


def test_complete_draft_gives_requirements() -> None:
    result = resolve(
        draft(budget_min=3_000_000, budget_max=3_500_000, budget_basis="per_person",
              currency="VND", accommodation_type="entire_home", minimum_bedrooms=3),
        today=TODAY,
    )  # fmt: skip

    assert result.question is None
    assert result.requirements is not None
    assert result.requirements.start_date == date(2027, 1, 15)
    assert result.requirements.accommodation is not None
    assert result.requirements.accommodation.minimum_bedrooms == 3


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"start_day": 15, "start_month": 12}, date(2026, 12, 15)),
        ({"start_day": 29, "start_month": 2}, date(2028, 2, 29)),
        ({"start_year": 2027}, date(2027, 1, 15)),
    ],
)
def test_year_is_filled_in_by_code(changes: dict[str, Any], expected: date) -> None:
    result = resolve(draft(**changes), today=TODAY)

    assert result.requirements is not None
    assert result.requirements.start_date == expected


@pytest.mark.parametrize(
    ("changes", "days"),
    [
        ({"return_date": {"day": 18, "month": 1}}, 4),
        ({"start_day": 30, "start_month": 12, "return_date": {"day": 2, "month": 1}}, 4),
    ],
)
def test_date_range_gives_the_duration(changes: dict[str, Any], days: int) -> None:
    result = resolve(draft(duration_days=None, duration_nights=None, **changes), today=TODAY)

    assert result.requirements is not None
    assert result.requirements.duration_days == days


def test_date_range_that_contradicts_the_duration_is_asked_about() -> None:
    result = resolve(draft(return_date={"day": 16, "month": 1}), today=TODAY)

    assert result.invalid == ("duration_days",)


def test_group_budget_is_divided_and_rounded_down() -> None:
    result = resolve(
        draft(budget_max=10_000_000, budget_basis="group_total", currency="VND", guest_count=3),
        today=TODAY,
    )

    assert result.requirements is not None
    assert result.requirements.budget_per_person is not None
    assert result.requirements.budget_per_person.maximum == Decimal(3_333_333)


def test_nights_alone_give_days() -> None:
    result = resolve(draft(duration_days=None, duration_nights=2), today=TODAY)

    assert result.requirements is not None
    assert result.requirements.duration_days == 3


@pytest.mark.parametrize(
    ("changes", "missing"),
    [
        ({"origin": None}, "origin"),
        ({"destination": None}, "destination"),
        ({"start_day": None}, "start_date"),
        ({"duration_days": None, "duration_nights": None}, "duration_days"),
        ({"guest_count": None}, "guest_count"),
        ({"budget_max": 5_000_000, "currency": "VND"}, "budget_basis"),
        ({"budget_max": 500, "budget_basis": "per_person"}, "currency"),
        ({"budget_min": 3, "budget_basis": "per_person", "currency": "USD"}, "budget_amount"),
    ],
)
def test_asks_for_what_is_missing(changes: dict[str, Any], missing: str) -> None:
    result = resolve(draft(**changes), today=TODAY)

    assert result.requirements is None
    assert result.missing == (missing,)
    assert result.question


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"start_day": 30, "start_month": 2}, "start_date"),
        ({"start_year": 2025}, "start_date"),
        ({"duration_nights": 1}, "duration_days"),
        ({"guest_count": 0}, "guest_count"),
        ({"guest_count": 80}, "guest_count"),
    ],
)
def test_asks_again_about_invalid_values(changes: dict[str, Any], field: str) -> None:
    result = resolve(draft(**changes), today=TODAY)

    assert result.requirements is None
    assert field in result.invalid
    assert result.question is not None
    assert "chưa hợp lệ" in result.question


def test_question_follows_the_users_language() -> None:
    result = resolve(draft(language="en", guest_count=None), today=TODAY)

    assert result.question == "How many people are travelling?"


def test_answer_is_merged_with_the_earlier_request() -> None:
    llm = FakeLLMClient(
        [
            draft(guest_count=None).model_dump(),
            draft(origin=None, destination=None, start_day=None, start_month=None,
                  duration_days=None, duration_nights=None, guest_count=6).model_dump(),
        ]
    )  # fmt: skip

    first = asyncio.run(extract_requirements(llm, "đi Đà Lạt", today=TODAY))
    second = asyncio.run(extract_requirements(llm, "6 người", today=TODAY, previous=first))

    assert second.requirements is not None
    assert second.requirements.guest_count == 6
    assert second.requirements.destination == "Đà Lạt"
    assert "guest_count" in llm.requests[1].prompt
    assert "đi Đà Lạt" not in llm.requests[1].prompt  # no conversation history is resent
