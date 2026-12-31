"""Stopping, resuming and parallel agents, with checkpoints in a real database and no live calls."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any

import pytest
from pydantic import BaseModel
from sqlalchemy import URL

from tests.unit.test_extraction import draft
from travelmind.contracts import TripRequirements
from travelmind.fakes import ANSWERS, demo_maps, demo_search
from travelmind.llm import FakeLLMClient, LLMError, LLMReply
from travelmind.orchestration import AGENTS, TripWorkflow, WorkflowError, open_checkpointer
from travelmind.runtime import run
from travelmind.tools import SearchError, SearchResult

TODAY = date(2026, 12, 1)
TRIP = TripRequirements(
    origin="Example City",
    destination="Example Town",
    start_date=TODAY,
    duration_days=3,
    guest_count=2,
)
AGENT_PURPOSES = sorted(ANSWERS)


class RoutedLLM(FakeLLMClient):
    """Agents run at the same time, so answers are chosen by purpose, not by order."""

    def __init__(self, *extractions: Any, broken: str = "", stuck: str = "") -> None:
        super().__init__()
        self.extractions = list(extractions)
        self.broken = broken
        self.stuck = stuck

    async def generate[OutputT: BaseModel](
        self, *, purpose: str, output_type: type[OutputT], **kwargs: Any
    ) -> LLMReply[OutputT]:
        if purpose == self.stuck:
            await asyncio.sleep(60)
        if purpose == self.broken:
            raise RuntimeError("a bug")
        if purpose == "extract_requirements":
            self.answers = [self.extractions.pop(0)]
        else:
            self.answers = [ANSWERS[purpose]]
        return await super().generate(purpose=purpose, output_type=output_type, **kwargs)

    @property
    def purposes(self) -> list[str]:
        return sorted(request.purpose for request in self.requests)


class DownSearch:
    async def search(self, query: str, *, max_searches: int = 2) -> SearchResult:
        raise SearchError("down")


Make = Callable[..., TripWorkflow]


def scenario(url: URL, body: Callable[[Make], Awaitable[Any]]) -> Any:
    async def main() -> Any:
        async with open_checkpointer(url) as saver:

            def make(llm: FakeLLMClient, search: Any = None, **options: Any) -> TripWorkflow:
                return TripWorkflow(llm, search or demo_search(), demo_maps(), saver, **options)

            return await body(make)

    return run(main())


def test_a_stopped_run_resumes_without_repeating_finished_steps(empty_database: URL) -> None:
    async def first(make: Make) -> None:
        llm = RoutedLLM(draft(origin="Example City", destination="Example Town").model_dump())
        outcome = await make(llm).start(
            "r1", today=TODAY, text="Đi Đà Lạt", pause_before=list(AGENTS)
        )
        assert outcome.next_step in AGENTS
        assert outcome.state["text"] == ""  # the request is not kept once it has been read

    async def second(make: Make) -> None:
        llm = RoutedLLM()  # no extraction answer: it must not be asked for again
        outcome = await make(llm).resume("r1")
        assert outcome.next_step is None
        assert llm.purposes == AGENT_PURPOSES

    scenario(empty_database, first)
    scenario(empty_database, second)  # a new connection, as after a restart


def test_agents_that_finished_are_not_run_again_after_a_timeout(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        slow = make(RoutedLLM(stuck="transport_options"), timeout_seconds=3)
        with pytest.raises(WorkflowError, match="timed out"):
            await slow.start("r1", today=TODAY, requirements=TRIP)

        llm = RoutedLLM()
        outcome = await make(llm).resume("r1")

        assert outcome.next_step is None
        assert llm.purposes == ["plan_itinerary", "transport_options"]
        assert outcome.state["failed_agents"] == []

    scenario(empty_database, body)


def test_all_four_agents_report(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        llm = RoutedLLM()

        outcome = await make(llm).start("r1", today=TODAY, requirements=TRIP)

        assert outcome.next_step is None
        assert llm.purposes == AGENT_PURPOSES
        assert all(outcome.state[name]["facts"] for name in AGENTS)  # type: ignore[literal-required]
        assert outcome.state["failed_agents"] == []
        assert outcome.state["itinerary"]["status"] == "success"
        first_day = outcome.state["itinerary"]["data"]["days"][0]["items"]
        assert [item["name"] for item in first_day] == ["lunch", "Example Lake", "dinner"]

    scenario(empty_database, body)


@pytest.mark.parametrize("how", ["turned off", "broken"])
def test_one_missing_agent_leaves_a_warning_and_the_rest(empty_database: URL, how: str) -> None:
    async def body(make: Make) -> None:
        if how == "turned off":
            workflow = make(RoutedLLM(), disabled=["transport"])
        else:
            workflow = make(RoutedLLM(broken="transport_options"))

        outcome = await workflow.start("r1", today=TODAY, requirements=TRIP)

        assert outcome.next_step is None
        assert outcome.state["failed_agents"] == ["transport"]
        assert any(w.startswith("transport: it ") for w in outcome.state["warnings"])
        assert not any("a bug" in w for w in outcome.state["warnings"])
        assert outcome.state["accommodation"]["facts"]

    scenario(empty_database, body)


def test_a_total_search_outage_finishes_and_says_so(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        workflow = make(RoutedLLM(), DownSearch())

        outcome = await workflow.start("r1", today=TODAY, requirements=TRIP)

        assert outcome.next_step is None
        # Transport still has the road from the map, so it is partial rather than failed.
        assert outcome.state["failed_agents"] == ["research", "accommodation", "activities"]
        assert any("search failed" in w for w in outcome.state["warnings"])

    scenario(empty_database, body)


def test_an_over_budget_plan_is_sent_back_and_then_stops(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        llm = RoutedLLM()
        tight = TripRequirements.model_validate(
            TRIP.model_dump() | {"budget_per_person": {"maximum": 500_000, "currency": "VND"}}
        )

        outcome = await make(llm).start("r1", today=TODAY, requirements=tight)

        assert outcome.next_step is None
        assert [r["target"] for r in outcome.state["revisions"]] == ["accommodation", "transport"]
        assert llm.purposes.count("accommodation_listings") == 2
        assert llm.purposes.count("transport_options") == 2
        assert llm.purposes.count("research_facts") == 1  # untouched
        assert outcome.state["budget"]["verdict"] == "over_budget"
        assert any("over budget by at least" in w for w in outcome.state["warnings"])
        ids = [s["id"] for s in outcome.state["accommodation"]["sources"]]
        assert ids == ["s1", "r1-s1"]

    scenario(empty_database, body)


def test_a_disabled_agent_is_not_sent_back(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        tight = TripRequirements.model_validate(
            TRIP.model_dump() | {"budget_per_person": {"maximum": 100_000, "currency": "VND"}}
        )

        outcome = await make(RoutedLLM(), disabled=["accommodation"]).start(
            "r1", today=TODAY, requirements=tight
        )

        assert [r["target"] for r in outcome.state["revisions"]] == ["transport"]

    scenario(empty_database, body)


def test_asks_the_user_and_continues_with_the_answer(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        llm = RoutedLLM(draft(guest_count=None).model_dump(), draft(guest_count=6).model_dump())
        workflow = make(llm)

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
        workflow = make(RoutedLLM(*[incomplete] * 4))

        outcome = await workflow.start("r1", today=TODAY, text="Đi Đà Lạt")
        for _ in range(3):
            outcome = await workflow.resume("r1", answer="không biết")

        assert outcome.next_step is None
        assert "requirements" not in outcome.state

    scenario(empty_database, body)


def test_run_ids_and_agent_names_are_checked(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        workflow = make(RoutedLLM(draft().model_dump()))
        await workflow.start("r1", today=TODAY, text="x", pause_before=list(AGENTS))

        with pytest.raises(WorkflowError, match="already exists"):
            await workflow.start("r1", today=TODAY, text="x")
        with pytest.raises(WorkflowError, match="unknown run"):
            await workflow.resume("nope")
        with pytest.raises(WorkflowError, match="not waiting"):
            await workflow.resume("r1", answer="5")
        with pytest.raises(WorkflowError, match="unknown agent"):
            make(RoutedLLM(), disabled=["flights"])

    scenario(empty_database, body)


def test_model_errors_while_reading_the_request_leave_it_resumable(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        workflow = make(RoutedLLM(LLMError("timed out")))
        with pytest.raises(WorkflowError, match="timed out"):
            await workflow.start("r1", today=TODAY, text="x")

        assert (await workflow.outcome("r1")).next_step == "extract"

    scenario(empty_database, body)
