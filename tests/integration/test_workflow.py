"""Stopping, resuming and parallel agents, with checkpoints in a real database and no live calls."""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import date, time
from decimal import Decimal
from typing import Any

import pytest
from alembic import command
from pydantic import BaseModel, HttpUrl
from sqlalchemy import URL

from tests.integration.test_database import alembic_config
from tests.unit.test_extraction import draft
from travelmind.config import LOCAL_USER
from travelmind.contracts import Money, Motorbike, TripRequirements
from travelmind.db.itineraries import ItineraryStore
from travelmind.fakes import ANSWERS, demo_maps, demo_search
from travelmind.llm import FakeLLMClient, LLMError, LLMReply
from travelmind.orchestration import (
    AGENTS,
    Action,
    Decision,
    PlannedVisit,
    TripWorkflow,
    WorkflowError,
    open_checkpointer,
)
from travelmind.runtime import run
from travelmind.schedule import minutes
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


class NewPages:
    """Each search finds the made-up text on a page not seen before."""

    def __init__(self) -> None:
        self.calls = 0

    async def search(self, query: str, *, max_searches: int = 2) -> SearchResult:
        result = await demo_search().search(query)
        self.calls += 1
        url = HttpUrl(f"https://example.com/{self.calls}")
        source = result.sources[0].model_copy(update={"url": url})
        return replace(result, sources=(source,))


class DownSearch:
    async def search(self, query: str, *, max_searches: int = 2) -> SearchResult:
        raise SearchError("down")


Make = Callable[..., TripWorkflow]


def scenario(url: URL, body: Callable[[Make], Awaitable[Any]]) -> Any:
    command.upgrade(alembic_config(url), "head")

    async def main() -> Any:
        store = ItineraryStore(url)
        async with open_checkpointer(url) as saver:

            def make(llm: FakeLLMClient, search: Any = None, **options: Any) -> TripWorkflow:
                return TripWorkflow(
                    llm, search or demo_search(), demo_maps(), saver, store=store, **options
                )

            make.store = store  # type: ignore[attr-defined]
            try:
                return await body(make)
            finally:
                await store.close()

    return run(main())


@pytest.mark.failure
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
        assert outcome.awaiting_version == 1
        assert llm.purposes == AGENT_PURPOSES

    scenario(empty_database, first)
    scenario(empty_database, second)  # a new connection, as after a restart


@pytest.mark.failure
def test_agents_that_finished_are_not_run_again_after_a_timeout(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        slow = make(RoutedLLM(stuck="transport_options"), timeout_seconds=3)
        with pytest.raises(WorkflowError, match="timed out"):
            await slow.start("r1", today=TODAY, requirements=TRIP)

        llm = RoutedLLM()
        outcome = await make(llm).resume("r1")

        assert outcome.awaiting_version == 1
        assert llm.purposes == ["plan_itinerary", "transport_options"]
        assert outcome.state["failed_agents"] == []

    scenario(empty_database, body)


def test_all_four_agents_report(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        llm = RoutedLLM()

        outcome = await make(llm).start("r1", today=TODAY, requirements=TRIP)

        assert outcome.awaiting_version == 1
        assert llm.purposes == AGENT_PURPOSES
        assert all(outcome.state[name]["facts"] for name in AGENTS)  # type: ignore[literal-required]
        assert outcome.state["failed_agents"] == []
        assert outcome.state["itinerary"]["status"] == "success"
        first_day = outcome.state["itinerary"]["data"]["days"][0]["items"]
        assert [item["name"] for item in first_day] == [
            "lunch",
            "Example Lake",
            "free time",
            "dinner",
            "free time",
        ]

    scenario(empty_database, body)


@pytest.mark.failure
@pytest.mark.parametrize("how", ["turned off", "broken"])
def test_one_missing_agent_leaves_a_warning_and_the_rest(empty_database: URL, how: str) -> None:
    async def body(make: Make) -> None:
        if how == "turned off":
            workflow = make(RoutedLLM(), disabled=["transport"])
        else:
            workflow = make(RoutedLLM(broken="transport_options"))

        outcome = await workflow.start("r1", today=TODAY, requirements=TRIP)

        assert outcome.awaiting_version == 1
        assert outcome.state["failed_agents"] == ["transport"]
        assert any(w.startswith("transport: it ") for w in outcome.state["warnings"])
        assert not any("a bug" in w for w in outcome.state["warnings"])
        assert outcome.state["accommodation"]["facts"]

    scenario(empty_database, body)


@pytest.mark.failure
def test_a_total_search_outage_finishes_and_says_so(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        workflow = make(RoutedLLM(), DownSearch())

        outcome = await workflow.start("r1", today=TODAY, requirements=TRIP)

        assert outcome.next_step is None
        # Transport still has the road from the map, so it is partial rather than failed.
        assert outcome.state["failed_agents"] == ["research", "accommodation", "activities"]
        assert any("search failed" in w for w in outcome.state["warnings"])

    scenario(empty_database, body)


@pytest.mark.failure
def test_an_over_budget_plan_is_sent_back_and_then_stops(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        llm = RoutedLLM()
        tight = TripRequirements.model_validate(
            TRIP.model_dump() | {"budget_per_person": {"maximum": 500_000, "currency": "VND"}}
        )

        outcome = await make(llm).start("r1", today=TODAY, requirements=tight)

        assert outcome.awaiting_version == 1
        assert [r["target"] for r in outcome.state["revisions"]] == ["accommodation", "transport"]
        assert llm.purposes.count("accommodation_listings") == 2
        assert llm.purposes.count("transport_options") == 2
        assert llm.purposes.count("research_facts") == 1  # untouched
        assert outcome.state["budget"]["verdict"] == "over_budget"
        assert any("over budget by at least" in w for w in outcome.state["warnings"])
        ids = [s["id"] for s in outcome.state["accommodation"]["sources"]]
        assert ids == ["s1"]  # the second look found the same page, so nothing is repeated
        assert len(outcome.state["accommodation"]["data"]["stays"]) == 1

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


def visits(version: Any) -> list[str]:
    days = version.content["itinerary"]["data"]["days"]
    return [i["name"] for d in days for i in d["items"] if i["kind"] == "activity"]


def test_a_plan_is_saved_as_a_draft_and_can_be_approved_or_rejected(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        workflow = make(RoutedLLM())
        for run_id, action, status in (("r1", Action.APPROVE, "approved"),
                                       ("r2", Action.REJECT, "rejected")):  # fmt: skip
            offered = await workflow.start(run_id, today=TODAY, requirements=TRIP)
            assert offered.awaiting_version == 1
            [saved] = await make.store.versions(LOCAL_USER, run_id)  # type: ignore[attr-defined]
            assert saved.status == "draft"

            done = await workflow.resume(run_id, decision=Decision(action=action))

            assert (done.next_step, done.state["version_status"]) == (None, status)
            [saved] = await make.store.versions(LOCAL_USER, run_id)  # type: ignore[attr-defined]
            assert saved.status == status

    scenario(empty_database, body)


def test_a_change_makes_a_new_version_and_keeps_the_old(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        llm = RoutedLLM()
        workflow = make(llm)
        await workflow.start("r1", today=TODAY, requirements=TRIP)
        llm.requests.clear()

        changed = await workflow.resume(
            "r1", decision=Decision(action=Action.CHANGE, remove=("example lake",))
        )

        assert changed.awaiting_version == 2
        assert llm.purposes == ["plan_itinerary"]  # no research is repeated
        first, second = await make.store.versions(LOCAL_USER, "r1")  # type: ignore[attr-defined]
        assert visits(first) == ["Example Lake", "Example Park"]
        assert visits(second) == ["Example Park"]
        assert second.change == "removed Example Lake"
        await workflow.resume("r1", decision=Decision(action=Action.APPROVE))
        versions = await make.store.versions(LOCAL_USER, "r1")  # type: ignore[attr-defined]
        assert [v.status for v in versions] == ["draft", "approved"]

    scenario(empty_database, body)


def test_a_motorbike_trip_takes_a_fuel_price_later_without_any_model(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        llm = RoutedLLM()
        workflow = make(llm)
        trip = TRIP.model_copy(update={"transport_preference": "xe máy"})
        offered = await workflow.start("r1", today=TODAY, requirements=trip)
        assert "transport_options" not in llm.purposes  # no fare is looked for
        [line] = [
            item["item"]
            for item in offered.state["budget"]["lines"]
            if item["item"]["category"] == "transport"
        ]
        assert line["status"] == "missing"

        llm.requests.clear()
        price = Motorbike(fuel_price_per_litre=Money(amount=Decimal(20_000), currency="VND"))
        changed = await workflow.resume(
            "r1", decision=Decision(action=Action.CHANGE, motorbike=price)
        )

        assert llm.purposes == []
        assert changed.awaiting_version == 2
        assert "transport" in changed.state["budget"]["by_category"]

    scenario(empty_database, body)


def test_new_times_plan_the_days_again_without_new_searches(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        llm = RoutedLLM()
        workflow = make(llm)
        await workflow.start("r1", today=TODAY, requirements=TRIP)
        llm.requests.clear()

        changed = await workflow.resume(
            "r1", decision=Decision(action=Action.CHANGE, departure_time=time(6))
        )

        assert llm.purposes == ["plan_itinerary"]
        assert changed.awaiting_version == 2
        assumed = changed.state["itinerary"]["data"]["assumptions"]
        assert assumed[0].startswith("you leave at 06:00 and arrive around")

    scenario(empty_database, body)


def edit(*days: list[tuple[str, int]]) -> Decision:
    return Decision(
        action=Action.EDIT,
        days=tuple(tuple(PlannedVisit(name=n, minutes=m) for n, m in day) for day in days),
    )


def test_an_edit_by_hand_is_saved_without_asking_any_model(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        llm = RoutedLLM()
        workflow = make(llm)
        await workflow.start("r1", today=TODAY, requirements=TRIP)
        llm.requests.clear()

        # Swap the days, change a length and add a place of the organizer's own.
        changed = await workflow.resume(
            "r1",
            decision=edit([("Example Park", 45)], [("Example Lake", 60), ("My own place", 30)], []),
        )

        assert llm.purposes == []
        assert changed.awaiting_version == 2
        first, second = await make.store.versions(LOCAL_USER, "r1")  # type: ignore[attr-defined]
        assert visits(first) == ["Example Lake", "Example Park"]
        assert visits(second) == ["Example Park", "Example Lake", "My own place"]
        assert second.change == "edited the schedule"
        [park] = [
            i for i in second.content["itinerary"]["data"]["days"][0]["items"]
            if i["name"] == "Example Park"
        ]  # fmt: skip
        assert minutes(time.fromisoformat(park["end"])) - minutes(
            time.fromisoformat(park["start"])
        ) == 45  # fmt: skip
        [own] = [
            a
            for a in second.content["activities"]["data"]["activities"]
            if a["name"] == "My own place"
        ]
        assert (own["opening_hours"], own["fee_low"]) == (None, None)  # nothing is guessed
        assert "My own place" in second.content["budget"]["missing"]
        assert changed.state.get("changes", 0) == 0  # not one of the five paid changes
        assert changed.state["edits"] == 1

    scenario(empty_database, body)


def test_what_is_taken_out_by_hand_is_not_added_back(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        workflow = make(RoutedLLM())
        await workflow.start("r1", today=TODAY, requirements=TRIP)

        changed = await workflow.resume("r1", decision=edit([("Example Park", 60)], [], []))

        assert changed.state["removed"] == ["Example Lake"]
        version = (await make.store.versions(LOCAL_USER, "r1"))[-1]  # type: ignore[attr-defined]
        assert visits(version) == ["Example Park"]

    scenario(empty_database, body)


def test_an_edit_that_changes_nothing_or_the_wrong_days_keeps_the_version(
    empty_database: URL,
) -> None:
    async def body(make: Make) -> None:
        workflow = make(RoutedLLM())
        offered = await workflow.start("r1", today=TODAY, requirements=TRIP)

        wrong = await workflow.resume("r1", decision=edit([("Example Park", 60)]))

        assert wrong.awaiting_version == offered.awaiting_version
        assert any("number of days" in w for w in wrong.state["warnings"])

    scenario(empty_database, body)


def test_a_change_in_words_redoes_only_what_it_affects(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        nothing = dict.fromkeys(draft().model_dump()) | {"language": "vi"}
        llm = RoutedLLM(
            nothing | {"budget_max": 9_000_000, "budget_basis": "per_person", "currency": "VND"},
            nothing | {"minimum_bedrooms": 2},
        )
        workflow = make(llm)
        await workflow.start("r1", today=TODAY, requirements=TRIP)

        llm.requests.clear()
        budget = await workflow.resume(
            "r1", decision=Decision(action=Action.CHANGE, text="9 triệu")
        )
        assert llm.purposes == ["extract_requirements"]
        assert budget.awaiting_version == 2
        assert budget.state["requirements"]["budget_per_person"]["maximum"] == "9000000"

        llm.requests.clear()
        rooms = await workflow.resume("r1", decision=Decision(action=Action.CHANGE, text="2 phòng"))
        assert llm.purposes == ["accommodation_listings", "extract_requirements"]
        assert rooms.awaiting_version == 3

    scenario(empty_database, body)


def test_changes_to_an_over_budget_plan_do_not_repeat_or_clash(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        nothing = dict.fromkeys(draft().model_dump()) | {"language": "vi"}
        money = {"budget_basis": "per_person", "currency": "VND"}
        llm = RoutedLLM(nothing | money | {"budget_max": 600_000})
        workflow = make(llm, NewPages())
        tight = TripRequirements.model_validate(
            TRIP.model_dump() | {"budget_per_person": {"maximum": 500_000, "currency": "VND"}}
        )
        await workflow.start("r1", today=TODAY, requirements=tight)

        llm.requests.clear()
        await workflow.resume(
            "r1", decision=Decision(action=Action.CHANGE, remove=("Example Lake",))
        )
        assert llm.purposes == ["plan_itinerary"]  # no new searches

        again = await workflow.resume(
            "r1", decision=Decision(action=Action.CHANGE, text="600 nghìn")
        )
        assert again.awaiting_version == 3
        ids = [s["id"] for s in again.state["accommodation"]["sources"]]
        assert len(ids) == len(set(ids))
        assert {i.split("-")[0] for i in ids if "-" in i} == {"c0r1", "c2r1"}

    scenario(empty_database, body)


def test_a_change_that_changes_nothing_keeps_the_same_version(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        workflow = make(RoutedLLM())
        await workflow.start("r1", today=TODAY, requirements=TRIP)

        same = await workflow.resume(
            "r1", decision=Decision(action=Action.CHANGE, remove=("Nowhere",))
        )

        assert same.awaiting_version == 1
        assert "change: there is no activity called Nowhere" in same.state["warnings"]

    scenario(empty_database, body)


def test_another_user_cannot_see_or_decide_a_run(empty_database: URL) -> None:
    async def body(make: Make) -> None:
        await make(RoutedLLM()).start("r1", today=TODAY, requirements=TRIP)
        stranger = uuid.uuid4()

        with pytest.raises(WorkflowError, match="unknown run"):
            await make(RoutedLLM(), user_id=stranger).resume(
                "r1", decision=Decision(action=Action.APPROVE)
            )
        assert await make.store.versions(stranger, "r1") == []  # type: ignore[attr-defined]

    scenario(empty_database, body)


def test_a_decision_must_match_what_it_asks_for() -> None:
    with pytest.raises(ValueError, match="needs text or activities"):
        Decision(action=Action.CHANGE)
    with pytest.raises(ValueError, match="needs text or activities"):
        Decision(action=Action.APPROVE, text="x")
