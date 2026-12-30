"""The common result every agent returns."""

from enum import StrEnum
from typing import Self

from pydantic import BaseModel, Field, model_validator

from travelmind.contracts.base import Contract, LongText, ShortText
from travelmind.contracts.facts import Fact, FactStatus, Source, SourceType


class AgentStatus(StrEnum):
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"
    NEEDS_INPUT = "needs_input"


class AgentResult[DataT: BaseModel](Contract):
    agent_name: ShortText
    status: AgentStatus
    data: DataT | None = None
    facts: tuple[Fact, ...] = ()
    sources: tuple[Source, ...] = ()
    warnings: tuple[LongText, ...] = ()
    missing_information: tuple[ShortText, ...] = ()
    execution_time_ms: int = Field(ge=0)

    @model_validator(mode="after")
    def _status_is_explained(self) -> Self:
        if self.status is AgentStatus.SUCCESS and self.data is None:
            raise ValueError("a successful result needs data")
        if self.status in (AgentStatus.PARTIAL, AgentStatus.FAILED) and not self.warnings:
            raise ValueError(f"a {self.status} result needs a warning explaining why")
        if self.status is AgentStatus.NEEDS_INPUT and not self.missing_information:
            raise ValueError("needs_input must say what is missing")
        return self

    @model_validator(mode="after")
    def _sources_resolve(self) -> Self:
        by_id = {source.id: source for source in self.sources}
        if len(by_id) != len(self.sources):
            raise ValueError("source ids must be unique")
        for fact in self.facts:
            unknown = [source_id for source_id in fact.source_ids if source_id not in by_id]
            if unknown:
                raise ValueError(f"fact cites unknown sources: {unknown}")
            # An agent cannot present what the user typed as independently verified.
            if fact.status is FactStatus.VERIFIED and all(
                by_id[source_id].type is SourceType.USER for source_id in fact.source_ids
            ):
                raise ValueError("a fact backed only by the user cannot be verified")
        return self
