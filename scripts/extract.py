"""Try requirement extraction. It costs a little per message.

uv run python scripts/extract.py "Đi Đà Lạt 4 ngày, 5 người"
Answer the questions it asks; press Enter on an empty line to stop.
"""

import asyncio
import sys
from datetime import datetime, timedelta, timezone

from travelmind.config import Settings
from travelmind.extraction import extract_requirements
from travelmind.llm import ClaudeClient, LLMError

VIETNAM = timezone(timedelta(hours=7))


async def main() -> int:
    client = ClaudeClient.from_settings(Settings())
    text = " ".join(sys.argv[1:]) or await asyncio.to_thread(input, "> ")
    result = None
    while text.strip():
        try:
            result = await extract_requirements(
                client, text, today=datetime.now(VIETNAM).date(), previous=result
            )
        except LLMError as error:
            print(f"Failed: {error}")
            return 1
        if result.requirements is not None:
            print(result.requirements.model_dump_json(indent=2, exclude_none=True))
            break
        print(result.question)
        try:
            text = await asyncio.to_thread(input, "> ")
        except EOFError:
            break
    print(f"model={client.model} cost=US${client.usage.total_cost_usd:.6f}")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(asyncio.run(main()))
