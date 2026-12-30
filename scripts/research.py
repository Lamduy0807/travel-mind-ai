"""Live research for one destination. It costs about US$0.03 (two web searches).

uv run python scripts/research.py "Đà Lạt"
"""

import asyncio
import sys
from datetime import date

from travelmind.agents import ResearchAgent
from travelmind.config import Settings
from travelmind.contracts import TripRequirements
from travelmind.llm import ClaudeClient
from travelmind.tools import ClaudeWebSearch


async def main() -> int:
    client = ClaudeClient.from_settings(Settings())
    requirements = TripRequirements(
        origin="TP.HCM",
        destination=" ".join(sys.argv[1:]) or "Đà Lạt",
        start_date=date(2027, 1, 15),
        duration_days=4,
        guest_count=5,
    )
    result = await ResearchAgent(client, ClaudeWebSearch(client)).run(requirements)
    print(f"status={result.status} facts={len(result.facts)} time={result.execution_time_ms}ms\n")
    for fact in result.facts:
        ids = ",".join(fact.source_ids)
        print(f"- {fact.subject} | {fact.attribute} | {fact.value} [{ids}] ({fact.status})")
    print("\nSources:")
    for source in result.sources:
        print(f"  [{source.id}] {source.url}")
    for warning in result.warnings:
        print(f"Warning: {warning}")
    usage = client.usage
    searches = sum(record.web_searches for record in usage.records)
    print(
        f"\nmodel={client.model} searches={searches} cost=US${usage.total_cost_usd:.5f} "
        f"unpriced_calls={usage.unpriced_calls}"
    )
    return 0 if result.facts else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(asyncio.run(main()))
