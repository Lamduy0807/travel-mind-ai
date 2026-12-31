import asyncio
from decimal import Decimal
from pathlib import Path

import pytest

from travelmind.comparison import (
    GuardedLLM,
    Ledger,
    RecordedSearch,
    SpendLimit,
    recorded_results,
    render,
    run_multi,
    run_single,
)
from travelmind.contracts import TripRequirements
from travelmind.fakes import ANSWERS, demo_llm, demo_maps, demo_search
from travelmind.llm import CallRecord
from travelmind.llm.fake import FakeLLMClient
from travelmind.tools import SearchResult

TRIP = TripRequirements.model_validate(
    {
        "origin": "Example City",
        "destination": "Example Town",
        "start_date": "2027-01-15",
        "duration_days": 3,
        "guest_count": 2,
    }
)
SINGLE = {
    "transport": ANSWERS["transport_options"]["selections"],
    "stays": ANSWERS["accommodation_listings"]["selections"],
    "activities": ANSWERS["activity_listings"]["selections"],
    "days": [{"day": 1, "visits": [{"name": "Example Lake", "minutes": 90}]}],
}


class PaidSearch:
    """Charges a cent for each search, and counts them."""

    def __init__(self) -> None:
        self.calls = 0

    async def search(self, query: str, *, max_searches: int = 2) -> SearchResult:
        self.calls += 1
        result = await demo_search().search(query)
        paid = CallRecord(
            purpose="web_search",
            model="fake",
            outcome="ok",
            duration_ms=1,
            cost_usd=Decimal("0.01"),
        )
        return SearchResult(query, result.findings, result.sources, calls=(paid,))


def test_the_limit_stops_a_call_before_it_is_made(tmp_path: Path) -> None:
    search = PaidSearch()
    ledger = Ledger(tmp_path / "spend.json", Decimal("0.03"))
    recorded = RecordedSearch(search, tmp_path / "saved.json", ledger)

    async def body() -> None:
        await recorded.search("one")
        with pytest.raises(SpendLimit):
            await recorded.search("two")  # 0.01 spent and 0.025 held would pass 0.03

    asyncio.run(body())

    assert search.calls == 1
    # The next run starts from what this one spent.
    assert Ledger(tmp_path / "spend.json", Decimal("0.03")).spent == Decimal("0.01")


def test_a_failed_call_is_charged_what_was_held_for_it(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path / "spend.json", Decimal(1))
    llm = GuardedLLM(FakeLLMClient([RuntimeError("lost")]), ledger)

    async def body() -> None:
        with pytest.raises(RuntimeError):
            await llm.generate(purpose="x", system="", prompt="", output_type=TripRequirements)

    asyncio.run(body())

    assert ledger.spent == Decimal("0.03")


def test_a_saved_search_is_not_paid_for_again(tmp_path: Path) -> None:
    search = PaidSearch()
    ledger = Ledger(tmp_path / "spend.json", Decimal(1))

    async def body() -> None:
        for _ in range(2):
            recorded = RecordedSearch(search, tmp_path / "saved.json", ledger)
            result = await recorded.search("same")
            assert result.findings

    asyncio.run(body())

    assert (search.calls, ledger.spent) == (1, Decimal("0.01"))


def test_both_versions_find_the_same_things_from_the_same_pages(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path / "spend.json", Decimal(1))
    search = RecordedSearch(demo_search(), tmp_path / "saved.json", ledger)

    async def body() -> None:
        multi = await run_multi(TRIP, GuardedLLM(demo_llm(), ledger), search, demo_maps())
        results = await recorded_results(search, list(dict.fromkeys(search.used)))
        one_call = GuardedLLM(FakeLLMClient([SINGLE]), ledger)
        single = await run_single(TRIP, one_call, results, demo_maps())

        for key in ("transport_priced", "stays_priced", "activities", "unsupported", "failed"):
            assert single[key] == multi[key], key
        assert (multi["model_calls"], single["model_calls"]) == (4, 1)
        assert (multi["planned"], single["planned"]) == (2, 2)  # code adds the one left out

        trips = [{"id": "T1", "multi": multi, "single": single}]
        text = render(trips, model="fake", search_cost=Decimal("0.06"))
        assert "| Model calls | 4 | 1 |" in text

    asyncio.run(body())
