from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from travelmind.freshness import OLD_HOURS, OLD_PRICES, mark_stale

pytestmark = pytest.mark.failure
FOUND = datetime(2026, 12, 1, tzinfo=UTC)


def source(name: str, retrieved: datetime = FOUND) -> dict[str, Any]:
    return {"id": name, "retrieved_at": retrieved.isoformat()}


def fact(attribute: str, status: str = "verified", source_id: str = "s1") -> dict[str, Any]:
    return {"attribute": attribute, "status": status, "source_ids": [source_id]}


def plan() -> dict[str, Any]:
    priced = {"price_low": {"amount": "1"}, "price_high": None, "status": "verified"}
    return {
        "warnings": ["already here"],
        "transport": {
            "sources": [source("s1")],
            "facts": [fact("price_per_person_one_way")],
            "data": {"options": [priced | {"source_ids": ["s1"]}]},
        },
        "activities": {
            "sources": [source("s1")],
            "facts": [fact("opening_hours"), fact("location")],
            "data": {"activities": [{"hours_source_id": "s1", "fee_source_id": None}]},
        },
        "budget": {
            "has_estimates": False,
            "lines": [
                {
                    "item": {
                        "category": "transport",
                        "amount": {"amount": "1"},
                        "status": "verified",
                        "source_ids": ["s1"],
                    }
                }
            ],
        },
    }


def test_recent_information_is_left_as_it_is() -> None:
    assert mark_stale(plan(), now=FOUND + timedelta(days=7)) == plan()


def test_old_prices_are_no_longer_verified() -> None:
    saved = plan()

    shown = mark_stale(saved, now=FOUND + timedelta(days=7, seconds=1))

    assert shown["warnings"] == ["already here", OLD_PRICES]
    assert shown["transport"]["data"]["options"][0]["status"] == "estimated"
    assert shown["transport"]["facts"][0]["status"] == "estimated"
    assert shown["budget"]["lines"][0]["item"]["status"] == "estimated"
    assert shown["budget"]["has_estimates"] is True
    assert shown["activities"]["facts"][0]["status"] == "verified"  # hours last longer
    assert saved == plan()  # what was saved is not touched


def test_opening_hours_are_flagged_after_a_month() -> None:
    shown = mark_stale(plan(), now=FOUND + timedelta(days=31))

    assert shown["warnings"] == ["already here", OLD_PRICES, OLD_HOURS]
    assert shown["activities"]["facts"][0]["status"] == "estimated"
    assert shown["activities"]["facts"][1]["status"] == "verified"  # no age rule for a location


def test_a_newer_page_that_agrees_keeps_a_price_current() -> None:
    saved = plan()
    saved["transport"]["sources"].append(source("s2", FOUND + timedelta(days=5)))
    saved["transport"]["data"]["options"][0]["source_ids"] = ["s1", "s2"]

    shown = mark_stale(saved, now=FOUND + timedelta(days=8))

    assert shown["transport"]["data"]["options"][0]["status"] == "verified"


@pytest.mark.parametrize("empty", [{}, {"question": "when?"}, {"budget": None, "transport": None}])
def test_a_plan_without_results_yet_is_fine(empty: dict[str, Any]) -> None:
    assert mark_stale(empty, now=FOUND) == empty
