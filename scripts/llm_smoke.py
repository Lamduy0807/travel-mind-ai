"""One small live call that shows its tokens and cost. It costs real money.

uv run python scripts/llm_smoke.py [model]
"""

import asyncio
import sys

from pydantic import BaseModel

from travelmind.config import Settings
from travelmind.llm import ClaudeClient, LLMError


class TripSummary(BaseModel):
    destination: str
    guest_count: int
    duration_days: int


async def main() -> int:
    settings = Settings()
    if len(sys.argv) > 1:
        settings = settings.model_copy(update={"llm_model": sys.argv[1]})
    client = ClaudeClient.from_settings(settings)
    try:
        reply = await client.generate(
            purpose="smoke_test",
            system="Extract the trip details.",
            prompt="Nhóm mình 5 người muốn đi Đà Lạt 4 ngày 3 đêm.",
            output_type=TripSummary,
            max_tokens=4000,
            effort="low",
        )
    except LLMError as error:
        print(f"Failed: {error}")
        return 1
    print(reply.output.model_dump_json())
    for call in reply.calls:
        cost = "unknown" if call.cost_usd is None else f"US${call.cost_usd:.6f}"
        print(
            f"model={call.model} input={call.input_tokens} output={call.output_tokens} "
            f"time={call.duration_ms}ms cost={cost}"
        )
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(asyncio.run(main()))
