"""Runs an evaluation set and reports quality, cost and latency.

All checks are code. Research cases check that sourced facts came back, not that they are true.
"""

import json
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from travelmind.agents import ResearchAgent
from travelmind.contracts import TripRequirements
from travelmind.extraction import Extraction, extract_requirements
from travelmind.llm import CallRecord, LLMClient, LLMError, UsageLog
from travelmind.tools import SearchProvider


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    category: str
    type: Literal["extraction", "research"]
    text: str | None = None
    destination: str | None = None
    language: Literal["vi", "en"] = "vi"
    expect: dict[str, Any]


class Dataset(BaseModel):
    name: str
    today: date
    cases: list[Case]


@dataclass(frozen=True)
class CaseResult:
    id: str
    category: str
    type: str
    passed: bool
    failures: tuple[str, ...]
    duration_ms: int
    cost_usd: str | None  # None means unknown


@dataclass(frozen=True)
class Services:
    llm: LLMClient
    search: SearchProvider
    usage: UsageLog


def check_extraction(result: Extraction, expect: dict[str, Any]) -> list[str]:
    """Returns one line per unmet expectation. An unknown expectation is an error, not a pass."""
    trip = result.requirements
    budget = trip.budget_per_person if trip else None
    stay = trip.accommodation if trip else None
    actual: dict[str, Any] = {
        "language": result.draft.language,
        "missing": sorted(result.missing),
        "invalid": sorted(result.invalid),
        "start_date": str(trip.start_date) if trip else None,
        "duration_days": trip.duration_days if trip else None,
        "guest_count": trip.guest_count if trip else None,
        "budget_minimum": str(budget.minimum) if budget else None,
        "budget_maximum": str(budget.maximum) if budget else None,
        "currency": budget.currency if budget else None,
        "accommodation_type": stay.type if stay else None,
        "minimum_bedrooms": stay.minimum_bedrooms if stay else None,
    }
    failures = []
    for name, wanted in expect.items():
        if name == "transport_contains":
            got = (trip.transport_preference if trip else None) or ""
            if wanted.casefold() not in got.casefold():
                failures.append(f"transport: expected to contain {wanted!r}, got {got!r}")
            continue
        if name not in actual:
            raise ValueError(f"unknown expectation: {name}")
        if name in ("missing", "invalid"):
            wanted = sorted(wanted)
        if actual[name] != wanted:
            failures.append(f"{name}: expected {wanted!r}, got {actual[name]!r}")
    if failures and trip is None:
        # Empty fields usually share one cause: something the app decided to ask about.
        failures.append(
            f"no trip because of missing={list(result.missing)} invalid={list(result.invalid)}"
        )
    if failures:  # what the model read, to tell a reading mistake from a code mistake
        failures.append(f"draft: {result.draft.model_dump_json(exclude_none=True)}")
    return failures


async def _run_research(case: Case, services: Services, today: date) -> list[str]:
    assert case.destination is not None  # noqa: S101 - a research case always has one
    trip = TripRequirements(
        origin="TP.HCM",
        destination=case.destination,
        start_date=date(today.year + 1, 1, 15),
        duration_days=4,
        guest_count=5,
    )
    result = await ResearchAgent(services.llm, services.search).run(trip, language=case.language)
    attributes = {fact.attribute for fact in result.facts}
    failures = []
    if len(result.facts) < case.expect["minimum_facts"]:
        failures.append(f"facts: {len(result.facts)} < {case.expect['minimum_facts']}")
    if len(result.sources) < case.expect["minimum_sources"]:
        failures.append(f"sources: {len(result.sources)} < {case.expect['minimum_sources']}")
    failures += [f"no {a} fact" for a in case.expect["attributes"] if a not in attributes]
    if failures:
        failures += [f"warning: {w}" for w in result.warnings]
    return failures


def _cost(calls: Sequence[CallRecord]) -> str | None:
    costs = [call.cost_usd for call in calls]
    known = [cost for cost in costs if cost is not None]
    return str(sum(known, Decimal(0))) if len(known) == len(costs) else None


async def run_case(case: Case, services: Services, today: date) -> CaseResult:
    before = len(services.usage.records)
    started = time.perf_counter()
    try:
        if case.type == "research":
            failures = await _run_research(case, services, today)
        else:
            assert case.text is not None  # noqa: S101 - an extraction case always has text
            result = await extract_requirements(services.llm, case.text, today=today)
            failures = check_extraction(result, case.expect)
    except LLMError as error:
        failures = [f"error: {error}"]
    return CaseResult(
        id=case.id,
        category=case.category,
        type=case.type,
        passed=not failures,
        failures=tuple(failures),
        duration_ms=round((time.perf_counter() - started) * 1000),
        cost_usd=_cost(services.usage.records[before:]),
    )


async def run_dataset(
    dataset: Dataset,
    cases: Sequence[Case],
    services: Services,
    on_result: Callable[[CaseResult], None] = lambda _: None,
) -> list[CaseResult]:
    results = []
    for case in cases:  # one at a time, so cost and latency belong to the right case
        results.append(await run_case(case, services, dataset.today))
        on_result(results[-1])
    return results


def percentile(values: Sequence[int], fraction: float) -> int:
    """Nearest rank: the smallest value that at least this share of values do not exceed."""
    ordered = sorted(values)
    rank = -(-len(ordered) * fraction // 1)
    return ordered[max(int(rank), 1) - 1]


def summarise(results: Sequence[CaseResult], *, model: str, dataset: str) -> dict[str, Any]:
    categories: dict[str, list[int]] = {}
    latency: dict[str, list[int]] = {}
    for result in results:
        passed = categories.setdefault(result.category, [0, 0])
        passed[0] += result.passed
        passed[1] += 1
        latency.setdefault(result.type, []).append(result.duration_ms)
    known = [Decimal(r.cost_usd) for r in results if r.cost_usd is not None]
    return {
        "dataset": dataset,
        "model": model,
        "passed": sum(r.passed for r in results),
        "total": len(results),
        "categories": categories,
        "cost_usd": str(sum(known, Decimal(0))),
        "unpriced_cases": len(results) - len(known),
        "latency_ms": {
            kind: {"median": percentile(v, 0.5), "max": max(v)} for kind, v in latency.items()
        },
        "results": [asdict(r) for r in results],
    }


def render(summary: dict[str, Any], previous: dict[str, Any] | None = None) -> str:
    passed, total = summary["passed"], summary["total"]
    lines = [
        f"# Evaluation report: {summary['dataset']}",
        "",
        f"Model: `{summary['model']}`",
        "",
        f"**Passed {passed} of {total} ({100 * passed / total:.0f}%)**",
        "",
        "| Category | Passed |",
        "|---|---:|",
        *(f"| {name} | {p} of {n} |" for name, (p, n) in summary["categories"].items()),
        "",
        "| Latency | Median | Slowest |",
        "|---|---:|---:|",
        *(
            f"| {kind} | {v['median'] / 1000:.1f} s | {v['max'] / 1000:.1f} s |"
            for kind, v in summary["latency_ms"].items()
        ),
        "",
        f"Estimated cost: US${Decimal(summary['cost_usd']):.4f}"
        + (f" ({summary['unpriced_cases']} case(s) of unknown cost)"
           if summary["unpriced_cases"] else ""),
    ]  # fmt: skip
    failed = [r for r in summary["results"] if not r["passed"]]
    if failed:
        lines += ["", "## Failures", ""]
        lines += [f"- **{r['id']}** ({r['category']}): {'; '.join(r['failures'])}" for r in failed]
    if previous:
        was = {r["id"]: r["passed"] for r in previous["results"]}
        now_failing = [r["id"] for r in failed if was.get(r["id"])]
        lines += [
            "",
            "## Compared with the previous run",
            "",
            f"Previous: {previous['passed']} of {previous['total']} on `{previous['model']}`, "
            f"US${Decimal(previous['cost_usd']):.4f}.",
            f"Newly failing: {', '.join(now_failing) or 'none'}.",
        ]
    return "\n".join(lines) + "\n"


def load_dataset(path: Path) -> Dataset:
    return Dataset.model_validate_json(path.read_text(encoding="utf-8"))


def save_report(summary: dict[str, Any], folder: Path, stamp: str) -> tuple[Path, str]:
    """Writes the report and its data, comparing with the newest earlier run."""
    folder.mkdir(parents=True, exist_ok=True)
    earlier = sorted(folder.glob(f"{summary['dataset']}-*.json"))
    previous = json.loads(earlier[-1].read_text(encoding="utf-8")) if earlier else None
    text = render(summary, previous)
    base = folder / f"{summary['dataset']}-{stamp}"
    base.with_suffix(".json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    base.with_suffix(".md").write_text(text, encoding="utf-8", newline="\n")
    return base.with_suffix(".md"), text
