"""Typed data passed between the API, the orchestrator, agents and tools."""

from travelmind.contracts.agent import AgentResult, AgentStatus
from travelmind.contracts.facts import Fact, FactStatus, Source, SourceType
from travelmind.contracts.money import Money
from travelmind.contracts.trip import (
    AccommodationPreference,
    AccommodationType,
    BudgetPerPerson,
    Motorbike,
    TripRequirements,
)

__all__ = [
    "AccommodationPreference",
    "AccommodationType",
    "AgentResult",
    "AgentStatus",
    "BudgetPerPerson",
    "Fact",
    "FactStatus",
    "Money",
    "Motorbike",
    "Source",
    "SourceType",
    "TripRequirements",
]
