"""Searches the web and keeps each quoted passage with its source. Shared by the agents."""

import asyncio
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from travelmind.contracts import Source
from travelmind.tools import Finding, SearchError, SearchProvider


@dataclass(frozen=True)
class Evidence:
    finding: Finding
    source: Source


def normalise(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def listing(evidence: dict[str, Evidence]) -> str:
    """The findings as the model sees them."""
    return "\n".join(
        f"[{key}] page: {item.source.title}\nquote: {item.finding.quote}"
        for key, item in evidence.items()
    )


async def gather_evidence(
    search: SearchProvider,
    queries: Sequence[str],
    warnings: list[str],
    *,
    max_searches: int,
) -> dict[str, Evidence]:
    """Run the searches and give findings and sources ids that are unique across them."""
    outcomes = await asyncio.gather(
        *(search.search(q, max_searches=max_searches) for q in queries),
        return_exceptions=True,
    )
    by_url: dict[str, Source] = {}
    evidence: dict[str, Evidence] = {}
    for outcome in outcomes:
        if isinstance(outcome, SearchError):
            warnings.append(f"search failed: {outcome}")
            continue
        if isinstance(outcome, BaseException):
            raise outcome
        warnings.extend(
            w if w.startswith("search failed") else f"search: {w}" for w in outcome.warnings
        )
        local = {source.id: source for source in outcome.sources}
        for finding in outcome.findings:
            source = local[finding.source_id]
            shared = by_url.setdefault(
                str(source.url), source.model_copy(update={"id": f"s{len(by_url) + 1}"})
            )
            evidence[f"f{len(evidence) + 1}"] = Evidence(finding, shared)
    return evidence
