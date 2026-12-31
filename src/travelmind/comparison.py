"""Compares one agent doing all the reading with several agents, on the same search results.

Both versions run the same code to check what the model picked, look places up, build the days and
count the budget. Only the model's part differs: one call over everything, or one call per agent.
Every paid call goes through a ledger that stops before a spending limit.
"""

import asyncio
import json
import re
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from travelmind.agents import accommodation, activities, itinerary, transport
from travelmind.agents.evidence import gather_evidence, listing
from travelmind.budget import calculate_budget
from travelmind.config import Effort
from travelmind.contracts import Source, TripRequirements
from travelmind.llm import CallRecord, LLMClient, LLMReply
from travelmind.review import plan_costs
from travelmind.schedule import ItemKind
from travelmind.tools import Finding, SearchError, SearchProvider, SearchResult
from travelmind.tools.maps import MapProvider

# Held back before a call, well above what one has cost so far. Unknown costs are charged this.
LLM_RESERVE = Decimal("0.03")
SEARCH_RESERVE = Decimal("0.025")


class SpendLimit(Exception):
    """Deliberately not an LLMError or SearchError: agents must not carry on past it."""


class Ledger:
    """What has been spent, kept in a file so that separate runs share one limit."""

    def __init__(self, path: Path, limit: Decimal) -> None:
        self.path = path
        self.limit = limit
        self.spent = Decimal(0)
        if path.exists():
            self.spent = Decimal(json.loads(path.read_text(encoding="utf-8"))["spent_usd"])
        self._held = Decimal(0)

    @asynccontextmanager
    async def hold(self, reserve: Decimal) -> AsyncIterator[list[Decimal]]:
        """Append the real cost to the list. If nothing is appended, the reserve is charged."""
        if self.spent + self._held + reserve > self.limit:
            raise SpendLimit(f"US${self.spent:.4f} spent of a US${self.limit} limit")
        self._held += reserve
        cost: list[Decimal] = []
        try:
            yield cost
        finally:
            self._held -= reserve
            self.spent += cost[0] if cost else reserve
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"spent_usd": str(self.spent)}), encoding="utf-8")


def _total(calls: Sequence[CallRecord]) -> Decimal | None:
    costs = [call.cost_usd for call in calls]
    known = [cost for cost in costs if cost is not None]
    return sum(known, Decimal(0)) if len(known) == len(costs) else None


class GuardedLLM:
    def __init__(self, llm: LLMClient, ledger: Ledger) -> None:
        self._llm = llm
        self._ledger = ledger
        self.calls: list[CallRecord] = []

    async def generate[OutputT: BaseModel](
        self,
        *,
        purpose: str,
        system: str,
        prompt: str,
        output_type: type[OutputT],
        max_tokens: int = 16000,
        effort: Effort | None = None,
    ) -> LLMReply[OutputT]:
        async with self._ledger.hold(LLM_RESERVE) as cost:
            reply = await self._llm.generate(
                purpose=purpose,
                system=system,
                prompt=prompt,
                output_type=output_type,
                max_tokens=max_tokens,
                effort=effort,
            )
            total = _total(reply.calls)
            if total is not None:
                cost.append(total)
        self.calls += reply.calls
        return reply


class RecordedSearch:
    """Searches once per query, ever. Later runs get the saved pages and pay nothing."""

    def __init__(self, inner: SearchProvider, path: Path, ledger: Ledger) -> None:
        self._inner = inner
        self._ledger = ledger
        self.path = path
        self.saved: dict[str, Any] = (
            json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        )
        self.used: list[str] = []  # queries in the order asked

    async def search(self, query: str, *, max_searches: int = 2) -> SearchResult:
        self.used.append(query)
        if query not in self.saved:
            async with self._ledger.hold(SEARCH_RESERVE) as cost:
                result = await self._inner.search(query, max_searches=max_searches)
                if result.cost_usd is not None:
                    cost.append(result.cost_usd)
            if not result.findings:
                return result  # nothing worth keeping, so a later run may try again
            self.saved[query] = {
                "findings": [asdict(finding) for finding in result.findings],
                "sources": [source.model_dump(mode="json") for source in result.sources],
                "warnings": list(result.warnings),
                "cost_usd": str(SEARCH_RESERVE if result.cost_usd is None else result.cost_usd),
                "input_tokens": sum(call.input_tokens for call in result.calls),
                "output_tokens": sum(call.output_tokens for call in result.calls),
            }
            self.path.parent.mkdir(parents=True, exist_ok=True)
            text = json.dumps(self.saved, ensure_ascii=False, indent=1)
            self.path.write_text(text, encoding="utf-8")
        kept = self.saved[query]
        return SearchResult(
            query=query,
            findings=tuple(Finding(**finding) for finding in kept["findings"]),
            sources=tuple(Source.model_validate(source) for source in kept["sources"]),
            warnings=tuple(kept["warnings"]),
        )


class CombinedSearch:
    """Hands one agent everything that all the searches found, with ids that do not clash.

    Make one for each agent: the first query gets it all, so findings keep the same order.
    """

    def __init__(self, results: Sequence[SearchResult]) -> None:
        sources: dict[str, Source] = {}
        findings: list[Finding] = []
        for result in results:
            local = {source.id: source for source in result.sources}
            for finding in result.findings:
                source = local[finding.source_id]
                shared = sources.setdefault(
                    str(source.url), source.model_copy(update={"id": f"s{len(sources) + 1}"})
                )
                findings.append(Finding(finding.claim, finding.quote, shared.id))
        self._all = SearchResult("all", tuple(findings), tuple(sources.values()))
        self._given = False

    async def search(self, query: str, *, max_searches: int = 2) -> SearchResult:
        if self._given:
            return SearchResult(query, (), ())
        self._given = True
        return self._all


class Visit(BaseModel):
    name: str
    minutes: int


class DayVisits(BaseModel):
    day: int
    visits: list[Visit]


class SingleAnswer(BaseModel):
    transport: list[transport.Selection]
    stays: list[accommodation.Selection]
    activities: list[activities.Selection]
    days: list[DayVisits]


SINGLE_PROMPT = "\n\n".join(
    [
        "You plan a whole trip from passages of web pages, in one answer with four parts.",
        "## transport\n" + transport.SYSTEM_PROMPT,
        "## stays\n" + accommodation.SYSTEM_PROMPT,
        "## activities\n" + activities.SYSTEM_PROMPT,
        "## days\nArrange the activities you picked into the days of the trip. For each day give "
        "their names in the order to visit them, with the minutes to spend at each. Put places "
        "that are close together on the same day, use each once, respect the time available, and "
        "leave out what does not fit. Do not give clock times.",
    ]
)


class _Chosen:
    """Stands in for the model inside each agent, with what the single call already picked."""

    def __init__(self, answer: SingleAnswer, destination: str) -> None:
        self._answer = answer
        self._destination = destination

    async def generate[OutputT: BaseModel](
        self, *, purpose: str, prompt: str, output_type: type[OutputT], **_: Any
    ) -> LLMReply[OutputT]:
        picked: Mapping[str, Sequence[BaseModel]] = {
            "transport_options": self._answer.transport,
            "accommodation_listings": self._answer.stays,
            "activity_listings": self._answer.activities,
        }
        if purpose in picked:
            data: dict[str, Any] = {"selections": [s.model_dump() for s in picked[purpose]]}
        else:
            data = self._days(prompt)
        return LLMReply(output=output_type.model_validate(data), calls=())

    def _days(self, prompt: str) -> dict[str, Any]:
        def key(name: str) -> str:
            return activities._key(name, self._destination)

        ids = {key(n): i for i, n in re.findall(r"^\[(a\d+)\] (.*) \| open ", prompt, re.M)}
        return {
            "days": [
                {
                    "day": day.day,
                    "visits": [
                        {"activity_id": ids[key(v.name)], "minutes": v.minutes}
                        for v in day.visits
                        if key(v.name) in ids
                    ],
                }
                for day in self._answer.days
            ]
        }


async def _plan(
    trip: TripRequirements,
    llm: LLMClient,
    searches: Sequence[SearchProvider],
    maps: MapProvider,
) -> dict[str, Any]:
    """The three research agents at once, then the itinerary and the budget. No revisions."""
    fares, stays, things = await asyncio.gather(
        transport.TransportAgent(llm, searches[0], maps).run(trip),
        accommodation.AccommodationAgent(llm, searches[1]).run(trip),
        activities.ActivityAgent(llm, searches[2], maps).run(trip),
    )
    found = (*things.data.activities, *things.data.unlocated) if things.data else ()
    planned = await itinerary.ItineraryAgent(llm, maps).run(trip, found)
    options = fares.data.options if fares.data else ()
    listed = stays.data.stays if stays.data else ()
    days = planned.data.days if planned.data else ()
    budget = calculate_budget(trip, plan_costs(trip, options, listed, found, days))
    suitable = [s for s in listed if s.fit is accommodation.Fit.SUITABLE]
    visits = [i for day in days for i in day.items if i.kind is ItemKind.ACTIVITY]
    return {
        "transport_options": len(options),
        "transport_priced": sum(o.price_low is not None for o in options),
        "stays_suitable": len(suitable),
        "stays_priced": sum(s.price_low is not None for s in suitable),
        "activities": len(found),
        "with_hours": sum(a.opening_hours is not None for a in found),
        "with_fee": sum(a.fee_low is not None for a in found),
        "planned": len(visits),
        "violations": len(planned.data.violations) if planned.data else 0,
        "budget_missing": len(budget.missing),
        "unsupported": (fares.data.rejected_options if fares.data else 0)
        + (stays.data.rejected_listings if stays.data else 0)
        + (things.data.rejected_listings if things.data else 0),
        "failed": sorted(
            r.agent_name for r in (fares, stays, things, planned) if r.status == "failed"
        ),
    }


def _measured(calls: Sequence[CallRecord], seconds: float) -> dict[str, Any]:
    total = _total(calls)
    return {
        "model_calls": len(calls),
        "input_tokens": sum(c.input_tokens for c in calls),
        "output_tokens": sum(c.output_tokens for c in calls),
        "model_cost_usd": None if total is None else str(total),
        "model_seconds": round(seconds, 1),
    }


async def run_multi(
    trip: TripRequirements, llm: GuardedLLM, search: RecordedSearch, maps: MapProvider
) -> dict[str, Any]:
    before = len(llm.calls)
    result = await _plan(trip, llm, (search, search, search), maps)
    calls = llm.calls[before:]
    # The research agents run at the same time; the itinerary waits for them.
    together = [c.duration_ms for c in calls if c.purpose != "plan_itinerary"]
    after = [c.duration_ms for c in calls if c.purpose == "plan_itinerary"]
    return result | _measured(calls, (max(together, default=0) + sum(after)) / 1000)


async def run_single(
    trip: TripRequirements,
    llm: GuardedLLM,
    results: Sequence[SearchResult],
    maps: MapProvider,
) -> dict[str, Any]:
    evidence = await gather_evidence(CombinedSearch(results), ["all"], [], max_searches=1)
    windows = [itinerary.day_window(n, trip) for n in range(1, trip.duration_days + 1)]
    available = "\n".join(
        f"Day {n}: from {a:%H:%M} to {b:%H:%M}" for n, (a, b) in enumerate(windows, start=1)
    )
    before = len(llm.calls)
    reply = await llm.generate(
        purpose="single_agent",
        system=SINGLE_PROMPT,
        prompt=(
            f"Origin: {trip.origin}\nDestination: {trip.destination}\n{available}\n"
            f"<findings>\n{listing(evidence)}\n</findings>"
        ),
        output_type=SingleAnswer,
        max_tokens=16000,
        effort="low",
    )
    chosen = _Chosen(reply.output, trip.destination)
    result = await _plan(trip, chosen, [CombinedSearch(results) for _ in range(3)], maps)
    calls = llm.calls[before:]
    return result | _measured(calls, sum(c.duration_ms for c in calls) / 1000)


async def recorded_results(search: RecordedSearch, queries: Sequence[str]) -> list[SearchResult]:
    """The saved results for these queries. A query without one found nothing."""
    missing = [q for q in queries if q not in search.saved]
    if len(missing) == len(queries):
        raise SearchError("none of the searches for this trip found anything")
    return [await search.search(q) for q in queries if q in search.saved]


ROWS = (
    ("transport_options", "Transport options"),
    ("transport_priced", "Transport options with a price"),
    ("stays_suitable", "Suitable stays"),
    ("stays_priced", "Suitable stays with a price"),
    ("activities", "Activities found"),
    ("with_hours", "Activities with opening hours"),
    ("with_fee", "Activities with an entrance fee"),
    ("planned", "Visits in the itinerary"),
    ("violations", "Schedule rules broken"),
    ("budget_missing", "Costs still missing"),
    ("unsupported", "Model picks the pages did not support"),
    ("model_calls", "Model calls"),
    ("input_tokens", "Input tokens"),
    ("output_tokens", "Output tokens"),
    ("model_cost_usd", "Model cost (US$)"),
    ("model_seconds", "Model time (s)"),
)


def render(trips: Sequence[dict[str, Any]], *, model: str, search_cost: Decimal) -> str:
    """Totals over the trips, then each trip."""

    def total(version: str, key: str) -> str:
        values = [t[version][key] for t in trips]
        if any(v is None for v in values):
            return "unknown"
        if key == "model_cost_usd":
            return f"{sum((Decimal(v) for v in values), Decimal(0)):.4f}"
        added = sum(values)
        return f"{added:,.1f}" if isinstance(added, float) else f"{added:,}"

    lines = [
        "# Single agent and multiple agents",
        "",
        f"Model: `{model}`. {len(trips)} trip(s). Both versions read the same saved search results",
        f"(searching cost US${search_cost:.4f}, once) and share the code that checks them.",
        "Revisions are left out of both.",
        "",
        "| Total over all trips | Multiple agents | Single agent |",
        "|---|---:|---:|",
        *(f"| {label} | {total('multi', key)} | {total('single', key)} |" for key, label in ROWS),
        "",
        "| Trip | Version | Priced transport | Priced stays | Activities | Visits | Failed |",
        "|---|---|---:|---:|---:|---:|---|",
    ]
    for trip in trips:
        for version, name in (("multi", "multiple"), ("single", "single")):
            r = trip[version]
            lines.append(
                f"| {trip['id']} | {name} | {r['transport_priced']} | {r['stays_priced']} "
                f"| {r['activities']} | {r['planned']} | {', '.join(r['failed']) or '-'} |"
            )
    return "\n".join(lines) + "\n"
