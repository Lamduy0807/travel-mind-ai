"""Shared settings and field types for all contracts."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Contract(BaseModel):
    """Immutable, and rejects unknown fields so that LLM mistakes are not silently dropped."""

    model_config = ConfigDict(extra="forbid", frozen=True)
