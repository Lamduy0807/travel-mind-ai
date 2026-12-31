"""The planning graph. Today: read the request, ask if needed, then research in parallel.

                      .-> research ------.
START -> extract -----+-> transport -----+-> combine -> itinerary -> review -> END
            ^  |      +-> accommodation -+                              |   ^
            |  v      '-> activities ----'                              v   |
          ask_user                                                      revise

Each agent is its own step, so its result is saved as soon as it finishes. An agent that fails
leaves a warning and the others carry on. The review may send one agent back, at most
MAX_REVISIONS times.
"""

from collections.abc import Awaitable, Callable, Collection
from datetime import date
from typing import Any, Protocol

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt
from pydantic import BaseModel

from travelmind.agents import ResearchAgent
from travelmind.agents.accommodation import AccommodationAgent, AccommodationData
from travelmind.agents.activities import Activity, ActivityAgent, ActivityData
from travelmind.agents.itinerary import ItineraryAgent, ItineraryData
from travelmind.agents.transport import TransportAgent, TransportData
from travelmind.budget import calculate_budget
from travelmind.contracts import AgentResult, AgentStatus, TripRequirements
from travelmind.extraction import Extraction, TripDraft, extract_requirements
from travelmind.llm import LLMClient
from travelmind.orchestration.merge import merge_results
from travelmind.orchestration.state import TravelState
from travelmind.review import (
    MAX_REVISIONS,
    Revision,
    Target,
    choose_revision,
    plan_costs,
    verdict_notes,
)
from travelmind.tools import SearchProvider
from travelmind.tools.maps import MapProvider

MAX_QUESTIONS = 3
AGENTS = ("research", "transport", "accommodation", "activities")


class _Step(Protocol):
    """LangGraph's node types need the parameter name, which Callable would lose."""

    async def __call__(self, state: TravelState) -> TravelState: ...


Graph = CompiledStateGraph[TravelState, None, TravelState, TravelState]


def _no_result(name: str, why: str) -> dict[str, Any]:
    result = AgentResult[BaseModel](
        agent_name=name, status=AgentStatus.FAILED, warnings=(why,), execution_time_ms=0
    )
    return result.model_dump(mode="json")


def _activities(state: TravelState) -> tuple[Activity, ...]:
    found = AgentResult[ActivityData].model_validate(state["activities"]).data
    return (*found.activities, *found.unlocated) if found else ()


def build_graph(
    llm: LLMClient,
    search: SearchProvider,
    maps: MapProvider,
    checkpointer: BaseCheckpointSaver[Any],
    *,
    disabled: Collection[str] = (),
) -> Graph:
    runners: dict[str, Callable[[TripRequirements, str], Awaitable[AgentResult[Any]]]] = {
        "research": lambda trip, language: ResearchAgent(llm, search).run(trip, language=language),
        "transport": lambda trip, language: TransportAgent(llm, search, maps).run(
            trip, language=language
        ),
        "accommodation": lambda trip, language: AccommodationAgent(llm, search).run(
            trip, language=language
        ),
        "activities": lambda trip, language: ActivityAgent(llm, search, maps).run(
            trip, language=language
        ),
    }

    def agent_step(name: str) -> _Step:
        async def step(state: TravelState) -> TravelState:
            if name in disabled:
                result = _no_result(name, "it was turned off")
            else:
                trip = TripRequirements.model_validate(state["requirements"])
                try:
                    done = await runners[name](trip, state.get("language", "vi"))
                    result = done.model_dump(mode="json")
                except Exception as error:  # one broken agent must not lose the others' work
                    # Only the kind of error: its message could repeat page text or user data.
                    result = _no_result(name, f"it stopped with {type(error).__name__}")
            return {name: result}  # type: ignore[misc]

        return step

    def combine(state: TravelState) -> TravelState:
        results: dict[str, Any] = dict(state)
        failed = [n for n in AGENTS if results[n]["status"] == AgentStatus.FAILED]
        warnings = [f"{n}: {warning}" for n in AGENTS for warning in results[n]["warnings"]]
        return {"warnings": warnings, "failed_agents": failed}

    async def plan_days(state: TravelState, excluded: Collection[str]) -> dict[str, Any]:
        trip = TripRequirements.model_validate(state["requirements"])
        try:
            activities = tuple(a for a in _activities(state) if a.name not in excluded)
            done = await ItineraryAgent(llm, maps).run(trip, activities)
            return done.model_dump(mode="json")
        except Exception as error:  # the research results must survive a planning fault
            return _no_result("itinerary", f"it stopped with {type(error).__name__}")

    async def itinerary(state: TravelState) -> TravelState:
        result = await plan_days(state, ())
        warnings = [f"itinerary: {warning}" for warning in result["warnings"]]
        return {"itinerary": result, "warnings": state["warnings"] + warnings}

    def review(state: TravelState) -> TravelState:
        trip = TripRequirements.model_validate(state["requirements"])
        transport = AgentResult[TransportData].model_validate(state["transport"]).data
        stays = AgentResult[AccommodationData].model_validate(state["accommodation"]).data
        planned = AgentResult[ItineraryData].model_validate(state["itinerary"]).data
        activities = _activities(state)
        days = planned.days if planned else ()
        report = calculate_budget(
            trip,
            plan_costs(
                trip,
                transport.options if transport else (),
                stays.stays if stays else (),
                activities,
                days,
            ),
        )
        done = state.get("revisions", [])
        revision = None
        if len(done) < MAX_REVISIONS:
            revision = choose_revision(
                trip,
                report,
                planned.violations if planned else (),
                activities,
                days,
                unavailable={Target(r["target"]) for r in done}
                | {Target(name) for name in disabled if name in set(Target)},
            )
        update: TravelState = {
            "budget": report.model_dump(mode="json"),
            "next_revision": revision.model_dump(mode="json") if revision else None,
        }
        if revision is None:
            notes = [f"budget: {note}" for note in verdict_notes(report)]
            update["warnings"] = state["warnings"] + notes
        return update

    async def revise(state: TravelState) -> TravelState:
        revision = Revision.model_validate(state["next_revision"])
        done = [*state.get("revisions", []), revision.model_dump(mode="json")]
        update: TravelState = {"revisions": done}
        if revision.target is Target.ITINERARY:
            excluded = [r["drop_activity"] for r in done if r["drop_activity"]]
            result = await plan_days(state, excluded)
            if result["data"] is not None:  # keep the old days if planning them again fails
                update["itinerary"] = result
            return update

        trip = TripRequirements.model_validate(state["requirements"])
        language = state.get("language", "vi")
        try:
            if revision.target is Target.ACCOMMODATION:
                stays = await AccommodationAgent(llm, search).run(
                    trip, language=language, max_price_per_night=revision.max_price
                )
                update["accommodation"] = merge_results(
                    state["accommodation"], stays.model_dump(mode="json"), "stays", f"r{len(done)}"
                )
            else:
                fares = await TransportAgent(llm, search, maps).run(
                    trip, language=language, max_fare=revision.max_price
                )
                update["transport"] = merge_results(
                    state["transport"], fares.model_dump(mode="json"), "options", f"r{len(done)}"
                )
        except Exception as error:  # a failed revision leaves what we had
            why = f"review: looking again at {revision.target} stopped with {type(error).__name__}"
            update["warnings"] = [*state["warnings"], why]
        return update

    def after_review(state: TravelState) -> str:
        return "revise" if state.get("next_revision") else END

    async def extract(state: TravelState) -> TravelState:
        if state.get("requirements"):
            return {}  # the caller already gave structured requirements
        previous = None
        if "draft" in state:
            previous = Extraction(
                draft=TripDraft.model_validate(state["draft"]),
                requirements=None,
                missing=tuple(state.get("missing", [])),
                invalid=tuple(state.get("invalid", [])),
            )
        result = await extract_requirements(
            llm, state["text"], today=date.fromisoformat(state["today"]), previous=previous
        )
        update: TravelState = {
            "text": "",
            "draft": result.draft.model_dump(mode="json"),
            "missing": list(result.missing),
            "invalid": list(result.invalid),
            "question": result.question,
        }
        if result.requirements is not None:
            update["requirements"] = result.requirements.model_dump(mode="json")
            update["language"] = result.draft.language
        return update

    def ask_user(state: TravelState) -> TravelState:
        answer = interrupt(state["question"])  # pauses here until the run is resumed
        return {"text": str(answer), "questions_asked": state.get("questions_asked", 0) + 1}

    def after_extract(state: TravelState) -> str | list[str]:
        if state.get("requirements"):
            return list(AGENTS)
        # Stop asking after a few rounds instead of looping for ever.
        return "ask_user" if state.get("questions_asked", 0) < MAX_QUESTIONS else END

    builder = StateGraph(TravelState)
    builder.add_node("extract", extract)
    builder.add_node("ask_user", ask_user)
    for name in AGENTS:
        builder.add_node(name, agent_step(name))
    builder.add_node("combine", combine)
    builder.add_node("itinerary", itinerary)
    builder.add_node("review", review)
    builder.add_node("revise", revise)
    builder.add_edge(START, "extract")
    builder.add_conditional_edges("extract", after_extract, ["ask_user", *AGENTS, END])
    builder.add_edge("ask_user", "extract")
    builder.add_edge(list(AGENTS), "combine")  # waits for all four
    builder.add_edge("combine", "itinerary")
    builder.add_edge("itinerary", "review")
    builder.add_conditional_edges("review", after_review, ["revise", END])
    builder.add_edge("revise", "review")
    return builder.compile(checkpointer=checkpointer)
