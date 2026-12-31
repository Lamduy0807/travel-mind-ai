"""The planning graph. Today: read the request, ask if needed, then research in parallel.

                      .-> research ------.
START -> extract -----+-> transport -----+-> combine -> itinerary -> END
            ^  |      +-> accommodation -+
            |  v      '-> activities ----'
          ask_user

Each agent is its own step, so its result is saved as soon as it finishes. An agent that fails
leaves a warning and the others carry on.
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
from travelmind.agents.accommodation import AccommodationAgent
from travelmind.agents.activities import ActivityAgent, ActivityData
from travelmind.agents.itinerary import ItineraryAgent
from travelmind.agents.transport import TransportAgent
from travelmind.contracts import AgentResult, AgentStatus, TripRequirements
from travelmind.extraction import Extraction, TripDraft, extract_requirements
from travelmind.llm import LLMClient
from travelmind.orchestration.state import TravelState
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

    async def itinerary(state: TravelState) -> TravelState:
        trip = TripRequirements.model_validate(state["requirements"])
        try:
            found = AgentResult[ActivityData].model_validate(state["activities"]).data
            activities = (*found.activities, *found.unlocated) if found else ()
            done = await ItineraryAgent(llm, maps).run(trip, activities)
            result = done.model_dump(mode="json")
        except Exception as error:  # the research results must survive a planning fault
            result = _no_result("itinerary", f"it stopped with {type(error).__name__}")
        warnings = [f"itinerary: {warning}" for warning in result["warnings"]]
        return {"itinerary": result, "warnings": state["warnings"] + warnings}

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
    builder.add_edge(START, "extract")
    builder.add_conditional_edges("extract", after_extract, ["ask_user", *AGENTS, END])
    builder.add_edge("ask_user", "extract")
    builder.add_edge(list(AGENTS), "combine")  # waits for all four
    builder.add_edge("combine", "itinerary")
    builder.add_edge("itinerary", END)
    return builder.compile(checkpointer=checkpointer)
