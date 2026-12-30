"""The interface agents use."""

from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel

from travelmind.config import Effort
from travelmind.llm.usage import CallRecord


class LLMError(Exception):
    """The model could not produce a usable answer."""


@dataclass(frozen=True)
class LLMReply[OutputT: BaseModel]:
    output: OutputT
    calls: tuple[CallRecord, ...]


class LLMClient(Protocol):
    async def generate[OutputT: BaseModel](
        self,
        *,
        purpose: str,
        system: str,
        prompt: str,
        output_type: type[OutputT],
        max_tokens: int = 16000,
        effort: Effort | None = None,
    ) -> LLMReply[OutputT]: ...
