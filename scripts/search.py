"""One live web search. It costs about US$0.01 per search plus tokens.

uv run python scripts/search.py "attractions in Da Lat"
"""

import asyncio
import sys

from travelmind.config import Settings
from travelmind.llm import ClaudeClient
from travelmind.tools import ClaudeWebSearch, SearchError


async def main() -> int:
    if len(sys.argv) < 2:
        print('Usage: uv run python scripts/search.py "your question"')
        return 2
    client = ClaudeClient.from_settings(Settings())
    try:
        result = await ClaudeWebSearch(client).search(" ".join(sys.argv[1:]), max_searches=1)
    except SearchError as error:
        print(f"Failed: {error}")
        return 1
    for finding in result.findings:
        print(f"- [{finding.source_id}] {finding.claim}")
    print("\nSources:")
    for source in result.sources:
        print(f"  [{source.id}] {source.title}\n       {source.url}")
    for warning in result.warnings:
        print(f"Warning: {warning}")
    cost = "unknown" if result.cost_usd is None else f"US${result.cost_usd:.5f}"
    print(f"\nmodel={client.model} searches={result.searches} cost={cost}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(asyncio.run(main()))
