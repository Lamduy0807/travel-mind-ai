"""A stand-in LLM for tests: returns prepared answers and records what it was asked."""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from travelmind.config import Effort
from travelmind.llm.base import LLMError, LLMReply
from travelmind.llm.usage import CallRecord


@dataclass(frozen=True)
class FakeRequest:
    purpose: str
    system: str
    prompt: str


class FakeLLMClient:
    """Each answer is used once, in order: data for the output type, or an exception to raise."""

    def __init__(self, answers: Iterable[Any] = ()) -> None:
        self.answers = list(answers)
        self.requests: list[FakeRequest] = []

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
        self.requests.append(FakeRequest(purpose, system, prompt))
        if not self.answers:
            raise LLMError("FakeLLMClient has no prepared answer left")
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        record = CallRecord(
            purpose=purpose, model="fake", outcome="ok", duration_ms=0, cost_usd=Decimal(0)
        )
        return LLMReply(output=output_type.model_validate(answer), calls=(record,))
