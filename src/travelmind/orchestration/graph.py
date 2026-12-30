"""The planning graph. Today: read the request, ask if needed, research.

START -> extract -> research -> END
            ^  |
            |  v
          ask_user
"""

from datetime import date
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt

from travelmind.agents import ResearchAgent
from travelmind.contracts import AgentStatus, TripRequirements
from travelmind.extraction import Extraction, TripDraft, extract_requirements
from travelmind.llm import LLMClient
from travelmind.orchestration.state import TravelState
from travelmind.tools import SearchProvider

MAX_QUESTIONS = 3


class StepFailedError(Exception):
    """A step produced nothing usable. It is not checkpointed, so resuming tries it again."""


Graph = CompiledStateGraph[TravelState, None, TravelState, TravelState]


def build_graph(
    llm: LLMClient, search: SearchProvider, checkpointer: BaseCheckpointSaver[Any]
) -> Graph:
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

    async def research(state: TravelState) -> TravelState:
        requirements = TripRequirements.model_validate(state["requirements"])
        result = await ResearchAgent(llm, search).run(
            requirements, language=state.get("language", "vi")
        )
        if result.status is AgentStatus.FAILED:
            raise StepFailedError("; ".join(result.warnings))
        return {"research": result.model_dump(mode="json")}

    def after_extract(state: TravelState) -> str:
        if state.get("requirements"):
            return "research"
        # Stop asking after a few rounds instead of looping for ever.
        return "ask_user" if state.get("questions_asked", 0) < MAX_QUESTIONS else END

    builder = StateGraph(TravelState)
    builder.add_node("extract", extract)
    builder.add_node("ask_user", ask_user)
    builder.add_node("research", research)
    builder.add_edge(START, "extract")
    builder.add_conditional_edges("extract", after_extract, ["ask_user", "research", END])
    builder.add_edge("ask_user", "extract")
    builder.add_edge("research", END)
    return builder.compile(checkpointer=checkpointer)
