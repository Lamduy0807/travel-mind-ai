"""Flags information in a plan that has not been checked for a while.

Saved plan versions never change, so this is worked out each time a plan is read. Prices older than
7 days and opening hours older than 30 days lose their "verified" status and get a warning. Nothing
is searched again by itself, because a search costs money.
"""

from copy import deepcopy
from datetime import datetime, timedelta
from typing import Any

PRICE_AGE = timedelta(days=7)
HOURS_AGE = timedelta(days=30)
OLD_PRICES = "prices were last checked over 7 days ago; check them again before you go"
OLD_HOURS = "opening hours were last checked over 30 days ago; check them again before you go"

VERIFIED, ESTIMATED = "verified", "estimated"
_PRICE_ATTRIBUTES = ("price", "price_per_night", "price_per_person_one_way",
                     "entrance_fee_per_person")  # fmt: skip
_LISTS = {"transport": ("options",), "accommodation": ("stays",)}


class _Ages:
    """When each source of one result was retrieved. Source ids are only unique within a result."""

    def __init__(self, result: dict[str, Any], now: datetime) -> None:
        self._now = now
        self._retrieved = {
            source["id"]: datetime.fromisoformat(source["retrieved_at"])
            for source in result.get("sources", [])
        }

    def older_than(self, source_ids: list[str], limit: timedelta) -> bool:
        """By the newest page cited: that is when the information was last seen to hold."""
        found = [self._retrieved[i] for i in source_ids if i in self._retrieved]
        return bool(found) and self._now - max(found) > limit


def _downgrade(entry: dict[str, Any]) -> None:
    if entry.get("status") == VERIFIED:
        entry["status"] = ESTIMATED


def mark_stale(plan: dict[str, Any], *, now: datetime) -> dict[str, Any]:
    """A copy of a plan snapshot, or a saved version's content, as it should be shown at `now`."""
    plan = deepcopy(plan)
    old_prices = old_hours = False
    ages: dict[str, _Ages] = {}

    for name in ("research", "transport", "accommodation", "activities"):
        result = plan.get(name)
        if not result:
            continue
        age = ages[name] = _Ages(result, now)
        for fact in result.get("facts", []):
            if fact["status"] == "missing":
                continue
            if fact["attribute"] in _PRICE_ATTRIBUTES:
                if age.older_than(fact["source_ids"], PRICE_AGE):
                    old_prices = True
                    _downgrade(fact)
            elif fact["attribute"] == "opening_hours" and age.older_than(
                fact["source_ids"], HOURS_AGE
            ):
                old_hours = True
                _downgrade(fact)
        data = result.get("data") or {}
        for key in _LISTS.get(name, ()):
            for entry in data.get(key, []):
                priced = entry.get("price_low") or entry.get("price_high")
                if priced and age.older_than(entry["source_ids"], PRICE_AGE):
                    old_prices = True
                    _downgrade(entry)
        if name == "activities":
            for activity in [*data.get("activities", []), *data.get("unlocated", [])]:
                fee_from = activity.get("fee_source_id")
                if fee_from and age.older_than([fee_from], PRICE_AGE):
                    old_prices = True
                hours_from = activity.get("hours_source_id")
                if hours_from and age.older_than([hours_from], HOURS_AGE):
                    old_hours = True

    budget: dict[str, Any] = plan.get("budget") or {"lines": []}
    for line in budget["lines"]:
        item = line["item"]
        age_of = ages.get(item["category"])
        if age_of and item["amount"] and age_of.older_than(item["source_ids"], PRICE_AGE):
            old_prices = True
            if item["status"] == VERIFIED:
                item["status"] = ESTIMATED
                budget["has_estimates"] = True

    found = [text for old, text in ((old_prices, OLD_PRICES), (old_hours, OLD_HOURS)) if old]
    if found:
        plan["warnings"] = [*(plan.get("warnings") or []), *found]
    return plan
