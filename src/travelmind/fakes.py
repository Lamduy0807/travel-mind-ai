"""Made-up answers for free demonstrations. The places do not exist."""

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel

from travelmind.contracts import Source, SourceType
from travelmind.extraction import TripDraft
from travelmind.llm import LLMReply
from travelmind.llm.fake import FakeLLMClient
from travelmind.tools import Finding, SearchResult

QUOTE = "Example Lake is free to visit."


class _DemoLLM(FakeLLMClient):
    """Answers by purpose, so it works in any process, whichever step runs first."""

    async def generate[OutputT: BaseModel](
        self, *, purpose: str, output_type: type[OutputT], **kwargs: Any
    ) -> LLMReply[OutputT]:
        print(f"[fake model call: {purpose}]")
        draft: dict[str, Any] = dict.fromkeys(TripDraft.model_fields)
        draft |= {
            "language": "vi",
            "origin": "Example City",
            "destination": "Example Town",
            "start_day": 15,
            "start_month": 1,
            "duration_days": 3,
            "guest_count": 2,
        }
        selection = {
            "finding_id": "f1",
            "subject": "Example Lake",
            "attribute": "price",
            "evidence": "free to visit",
        }
        self.answers = [draft if purpose == "extract_requirements" else {"selections": [selection]}]
        return await super().generate(purpose=purpose, output_type=output_type, **kwargs)


class _DemoSearch:
    async def search(self, query: str, *, max_searches: int = 2) -> SearchResult:
        print("[fake search]")
        source = Source(
            id="s1",
            type=SourceType.THIRD_PARTY,
            title="Made-up page",
            url="https://example.com/",
            retrieved_at=datetime.now(UTC),
        )
        return SearchResult(query, (Finding(QUOTE, QUOTE, "s1"),), (source,))


def demo_llm() -> _DemoLLM:
    return _DemoLLM()


def demo_search() -> _DemoSearch:
    return _DemoSearch()
