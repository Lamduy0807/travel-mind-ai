"""The 40-case evaluation: 35 requests to read, and 5 trips planned two ways. It costs money.

uv run python scripts/compare.py --fake      # free, made-up answers
uv run python scripts/compare.py             # live, stops before US$0.95 in all

The limit covers every run of this script together (evals/spend-t213.json). Search results are
saved in evals/recordings/, so a second run pays for the model only.
"""

import argparse
import asyncio
import json
import sys
import tempfile
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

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
from travelmind.config import Settings
from travelmind.contracts import TripRequirements
from travelmind.evaluation import Services, load_dataset, run_dataset, save_report, summarise
from travelmind.fakes import ANSWERS, demo_llm, demo_maps, demo_search
from travelmind.llm import ClaudeClient, LLMClient, UsageLog
from travelmind.llm.fake import FakeLLMClient
from travelmind.tools import ClaudeWebSearch, SearchError, SearchProvider
from travelmind.tools.http import JsonClient
from travelmind.tools.maps import MapProvider, OsmMaps

ROOT = Path(__file__).resolve().parent.parent
LIMIT = Decimal("0.95")  # under the US$1 agreed for this task

FAKE_SINGLE = {
    "transport": ANSWERS["transport_options"]["selections"],
    "stays": ANSWERS["accommodation_listings"]["selections"],
    "activities": ANSWERS["activity_listings"]["selections"],
    "days": [{"day": 1, "visits": [{"name": "Example Lake", "minutes": 90}]}],
}


class _FakeSingle:
    """The demo model, plus an answer for the one call it does not know."""

    def __init__(self) -> None:
        self._demo = demo_llm()

    async def generate(self, **kwargs: Any) -> Any:
        if kwargs["purpose"] == "single_agent":
            return await FakeLLMClient([FAKE_SINGLE]).generate(**kwargs)
        return await self._demo.generate(**kwargs)


async def compare_trips(
    llm: GuardedLLM, search: RecordedSearch, maps: MapProvider, only: list[str]
) -> list[dict[str, Any]]:
    cases = json.loads((ROOT / "evals" / "trips.json").read_text(encoding="utf-8"))["trips"]
    done = []
    for case in cases:
        if only and case["id"] not in only:
            continue
        trip = TripRequirements.model_validate(case["requirements"])
        first = len(search.used)
        print(f"{case['id']}: multiple agents…", flush=True)
        multi = await run_multi(trip, llm, search, maps)
        queries = list(dict.fromkeys(search.used[first:]))
        print(f"{case['id']}: single agent…", flush=True)
        try:
            results = await recorded_results(search, queries)
        except SearchError as error:
            print(f"{case['id']}: left out, {error}")
            continue
        single = await run_single(trip, llm, results, maps)
        done.append({"id": case["id"], "queries": queries, "multi": multi, "single": single})
    return done


async def main() -> int:
    parser = argparse.ArgumentParser(description="Compare the two versions (costs money).")
    parser.add_argument("--fake", action="store_true", help="made-up answers, free")
    parser.add_argument("--skip-requests", action="store_true", help="only the trips")
    parser.add_argument("--skip-trips", action="store_true", help="only the request reading")
    parser.add_argument("--trip", nargs="+", default=[])
    args = parser.parse_args()

    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M")
    reports = ROOT / "evals" / "reports"
    with tempfile.TemporaryDirectory() as scratch:
        folder = Path(scratch) if args.fake else ROOT / "evals"
        ledger = Ledger(folder / "spend-t213.json", LIMIT)
        llm_used: LLMClient
        searcher: SearchProvider
        maps: MapProvider
        if args.fake:
            usage, llm_used, searcher = UsageLog(), _FakeSingle(), demo_search()
            maps, model = demo_maps(), "fake"
        else:
            client = ClaudeClient.from_settings(Settings())
            usage, llm_used, searcher = client.usage, client, ClaudeWebSearch(client)
            maps, model = OsmMaps(JsonClient(cache_dir=ROOT / ".cache")), client.model
        llm = GuardedLLM(llm_used, ledger)
        search = RecordedSearch(searcher, folder / "recordings" / "trips.json", ledger)
        print(f"Spent so far: US${ledger.spent:.4f} of US${LIMIT}")
        try:
            if not args.skip_requests and not args.fake:
                dataset = load_dataset(ROOT / "evals" / "milestone2.json")
                services = Services(llm=llm, search=search, usage=usage)
                results = await run_dataset(dataset, dataset.cases, services)
                summary = summarise(results, model=model, dataset=dataset.name)
                path, text = save_report(summary, reports, stamp)
                print(f"\n{text}\nSaved to {path.relative_to(ROOT)}")
            if not args.skip_trips:
                trips = await compare_trips(llm, search, maps, args.trip)
                cost = sum(
                    (Decimal(search.saved[q]["cost_usd"]) for t in trips for q in t["queries"]
                     if q in search.saved),
                    Decimal(0),
                )  # fmt: skip
                text = render(trips, model=model, search_cost=cost)
                print(f"\n{text}")
                if not args.fake and trips:
                    base = reports / f"comparison-{stamp}"
                    base.with_suffix(".md").write_text(text, encoding="utf-8", newline="\n")
                    data = json.dumps(trips, ensure_ascii=False, indent=2) + "\n"
                    base.with_suffix(".json").write_text(data, encoding="utf-8", newline="\n")
                    print(f"Saved to {base.relative_to(ROOT)}.md")
        except SpendLimit as stopped:
            print(f"Stopped at the spending limit: {stopped}")
            return 1
        finally:
            print(f"Spent in all: US${ledger.spent:.4f} of US${LIMIT}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(asyncio.run(main()))
