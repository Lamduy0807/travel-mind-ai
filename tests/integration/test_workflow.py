"""Stopping and resuming, with checkpoints in a real database and no live calls."""

from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any

import pytest
from sqlalchemy import URL

from tests.unit.test_extraction import draft
from tests.unit.test_research_agent import FakeSearch, found, pick
from travelmind.contracts import TripRequirements
from travelmind.llm import FakeLLMClient, LLMError
from travelmind.orchestration import TripWorkflow, WorkflowError, open_checkpointer
from travelmind.runtime import run
from travelmind.tools import SearchError

TODAY = date(2026, 12, 1)
PICKS = {"selections": [pick()]}


def searches() -> FakeSearch:
    return FakeSearch(found("https://example.com/a"), found("https://example.com/b"))


Make = Callable[[FakeLLMClient, FakeSearch], TripWorkflow]


def scenario(url: URL, body: Callable[[Make], Awaitable[Any]]) -> Any:
    async def main() -> Any:
        async with open_checkpointer(url) as saver:
            return await body(lambda llm, search: TripWorkflow(llm, search, saver))

    return run(main())


def test_a_stopped_run_resumes_without_repeating_finished_steps(empty_database: URL) -> None:
    async def first(make: Make) -> None:
        llm, search = FakeLLMClient([draft().model_dump()]), FakeSearch()
        outcome = await make(llm, search).start(
            "r1", today=TODAY, text="Đi Đà Lạt", pause_before=["research"]
        )
        assert outcome.next_step == "research"
        assert outcome.state["text"] == ""  # the request is not kept once it has been read

    async def second(make: Make) -> None:
        llm = FakeLLMClient([PICKS])  # no extraction answer: it must not be asked for again
        outcome = await make(llm, searches()).resume("r1")
        assert outcome.next_step is None
        assert len(outcome.state["research"]["facts"]) == 1
        assert [r.purpose for r in llm.requests] == ["research_facts"]

    scenario(empty_database, first)
    scenario(empty_database, second)  # a new connection, as after a restart


def test_a_failed_step_is_retried_on_resume(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        down = FakeSearch(SearchError("down"), SearchError("down"))
        broken = make(FakeLLMClient([draft().model_dump()]), down)
        with pytest.raises(WorkflowError, match="search failed"):
            await broken.start("r1", today=TODAY, text="Đi Đà Lạt")

        llm = FakeLLMClient([PICKS])
        outcome = await make(llm, searches()).resume("r1")

        assert outcome.next_step is None
        assert [r.purpose for r in llm.requests] == ["research_facts"]

    scenario(empty_database, body)


def test_asks_the_user_and_continues_with_the_answer(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        llm = FakeLLMClient(
            [draft(guest_count=None).model_dump(), draft(guest_count=6).model_dump(), PICKS]
        )
        workflow = make(llm, searches())

        asked = await workflow.start("r1", today=TODAY, text="Đi Đà Lạt")
        assert asked.question == "Có bao nhiêu người đi?"
        assert (await workflow.resume("r1")).question == asked.question  # no answer, no calls
        assert len(llm.requests) == 1

        done = await workflow.resume("r1", answer="6 người")
        assert done.next_step is None
        assert done.state["requirements"]["guest_count"] == 6

    scenario(empty_database, body)


def test_stops_asking_after_three_questions(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        incomplete = draft(guest_count=None).model_dump()
        workflow = make(FakeLLMClient([incomplete] * 4), FakeSearch())

        outcome = await workflow.start("r1", today=TODAY, text="Đi Đà Lạt")
        for _ in range(3):
            outcome = await workflow.resume("r1", answer="không biết")

        assert outcome.next_step is None
        assert "requirements" not in outcome.state

    scenario(empty_database, body)


def test_structured_requirements_skip_extraction(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        trip = TripRequirements(
            origin="A", destination="B", start_date=TODAY, duration_days=2, guest_count=1
        )
        llm = FakeLLMClient([PICKS])

        outcome = await make(llm, searches()).start("r1", today=TODAY, requirements=trip)

        assert outcome.next_step is None
        assert [r.purpose for r in llm.requests] == ["research_facts"]

    scenario(empty_database, body)


def test_run_ids_are_checked(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        workflow = make(FakeLLMClient([draft().model_dump()]), FakeSearch())
        await workflow.start("r1", today=TODAY, text="x", pause_before=["research"])

        with pytest.raises(WorkflowError, match="already exists"):
            await workflow.start("r1", today=TODAY, text="x")
        with pytest.raises(WorkflowError, match="unknown run"):
            await workflow.resume("nope")
        with pytest.raises(WorkflowError, match="not waiting"):
            await workflow.resume("r1", answer="5")

    scenario(empty_database, body)


def test_model_errors_leave_the_run_resumable(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        workflow = make(FakeLLMClient([LLMError("timed out")]), FakeSearch())
        with pytest.raises(WorkflowError, match="timed out"):
            await workflow.start("r1", today=TODAY, text="x")

        assert (await workflow.outcome("r1")).next_step == "extract"

    scenario(empty_database, body)
