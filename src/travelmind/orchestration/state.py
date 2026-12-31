"""Workflow state. Plain JSON values only, so that checkpoints stay readable across versions."""

from typing import Any, TypedDict


class TravelState(TypedDict, total=False):
    text: str  # the latest thing the user wrote; emptied once it has been read
    user_id: str
    today: str  # fixed at the start, so a resumed run resolves dates the same way
    language: str

    draft: dict[str, Any]
    missing: list[str]
    invalid: list[str]
    question: str | None
    questions_asked: int

    requirements: dict[str, Any]
    # One AgentResult per agent, written as each finishes.
    research: dict[str, Any]
    transport: dict[str, Any]
    accommodation: dict[str, Any]
    activities: dict[str, Any]
    itinerary: dict[str, Any]

    budget: dict[str, Any]  # the last BudgetReport
    next_revision: dict[str, Any] | None
    revisions: list[dict[str, Any]]  # the ones carried out, in order

    version: int  # of the latest saved itinerary
    version_status: str  # draft, approved or rejected
    change: dict[str, Any] | None  # a Decision waiting to be carried out; its text is then dropped
    change_note: str | None
    changes: int
    removed: list[str]  # activities the organizer asked to leave out
    edits: int  # of the schedule, by hand
    hand_edited: bool  # the review must not undo what was arranged by hand
    replan_days: bool

    warnings: list[str]
    failed_agents: list[str]
