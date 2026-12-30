"""Request and response bodies."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from travelmind.contracts import TripRequirements
from travelmind.extraction import Language, TripDraft


class Previous(BaseModel):
    """Send back what a needs_input reply returned, together with the answer."""

    draft: TripDraft
    missing: list[str] = []
    invalid: list[str] = []


class CreateTrip(BaseModel):
    """Send either free text or structured requirements."""

    model_config = ConfigDict(extra="forbid")

    text: str | None = Field(default=None, min_length=1, max_length=2000)
    previous: Previous | None = None
    requirements: TripRequirements | None = None
    language: Language = "vi"

    @model_validator(mode="after")
    def _one_kind_of_input(self) -> Self:
        if (self.text is None) == (self.requirements is None):
            raise ValueError("send exactly one of text or requirements")
        if self.previous is not None and self.text is None:
            raise ValueError("previous only goes with text")
        return self


class TripOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str
    language: str
    requirements: TripRequirements
    created_at: datetime


class CreateTripReply(BaseModel):
    status: Literal["created", "needs_input"]
    trip: TripOut | None = None
    question: str | None = None
    previous: Previous | None = None


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    agent_run_id: uuid.UUID
    key: str
    type: str
    title: str
    url: str | None
    retrieved_at: datetime
    published_on: date | None
    expires_at: datetime | None


class AgentRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    trip_id: uuid.UUID | None
    agent_name: str
    status: str
    duration_ms: int
    model: str | None
    input_tokens: int
    output_tokens: int
    web_searches: int
    cost_usd: Decimal | None
    warnings: list[str]
    facts: list[dict[str, Any]]
    created_at: datetime
