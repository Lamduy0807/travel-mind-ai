"""The planning graph. Today: read the request, ask if needed, then research in parallel.

                      .-> research ------.
START -> extract -----+-> transport -----+-> combine -> itinerary -> review -> save_draft
            ^  |      +-> accommodation -+                  ^           |   ^         |
            |  v      '-> activities ----'                  |           v   |         v
          ask_user                                          |          revise      approval -> END
                                                            '---------- replan <------' (change)

Each agent is its own step, so its result is saved as soon as it finishes. An agent that fails
leaves a warning and the others carry on. The review may send one agent back, at most
MAX_REVISIONS times. Each plan is saved as a new version before the organizer is asked; a change
redoes only what it makes stale.
"""

import asyncio
import uuid
from collections.abc import Awaitable, Callable, Collection
from datetime import date
from typing import Any, Protocol

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt
from pydantic import BaseModel

from travelmind.agents import ResearchAgent
from travelmind.agents.accommodation import AccommodationAgent, AccommodationData
from travelmind.agents.activities import Activity, ActivityAgent, ActivityData
from travelmind.agents.itinerary import ItineraryAgent, ItineraryData
from travelmind.agents.text import fold
from travelmind.agents.transport import TransportAgent, TransportData
from travelmind.budget import calculate_budget
from travelmind.contracts import AgentResult, AgentStatus, TripRequirements
from travelmind.db.itineraries import ItineraryStore
from travelmind.extraction import Extraction, TripDraft, extract_requirements
from travelmind.llm import LLMClient
from travelmind.motorbike import by_motorbike
from travelmind.orchestration.edit import resolve_visits, with_places
from travelmind.orchestration.merge import merge_results
from travelmind.orchestration.replan import (
    Action,
    Decision,
    agents_to_rerun,
    changed_fields,
    draft_from,
    needs_new_days,
)
from travelmind.orchestration.state import TravelState
from travelmind.review import (
    MAX_REVISIONS,
    Revision,
    Target,
    choose_revision,
    plan_costs,
    verdict_notes,
)
from travelmind.schedule import ItemKind, minutes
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


def _visited(data: ItineraryData) -> list[str]:
    return [i.name for day in data.days for i in day.items if i.kind is ItemKind.ACTIVITY]


def _arranged(data: ItineraryData) -> list[list[tuple[str, int]]]:
    return [
        [
            (i.name, minutes(i.end) - minutes(i.start))
            for i in day.items
            if i.kind is ItemKind.ACTIVITY
        ]
        for day in data.days
    ]


def _wanted(decision: Decision) -> list[list[tuple[str, int]]]:
    return [[(v.name, v.minutes) for v in day] for day in decision.days or ()]


def _warnings(results: dict[str, Any]) -> list[str]:
    return [f"{n}: {warning}" for n in AGENTS for warning in results[n]["warnings"]]


def build_graph(
    llm: LLMClient,
    search: SearchProvider,
    maps: MapProvider,
    checkpointer: BaseCheckpointSaver[Any],
    *,
    store: ItineraryStore,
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
        return {"warnings": _warnings(results), "failed_agents": failed}

    async def plan_days(state: TravelState, excluded: Collection[str]) -> dict[str, Any]:
        trip = TripRequirements.model_validate(state["requirements"])
        try:
            activities = tuple(a for a in _activities(state) if a.name not in excluded)
            transport = AgentResult[TransportData].model_validate(state["transport"]).data
            road = transport.road if transport else None
            done = await ItineraryAgent(llm, maps).run(trip, activities, road)
            return done.model_dump(mode="json")
        except Exception as error:  # the research results must survive a planning fault
            return _no_result("itinerary", f"it stopped with {type(error).__name__}")

    async def itinerary(state: TravelState) -> TravelState:
        result = await plan_days(state, state.get("removed", []))
        kept = [w for w in state["warnings"] if not w.startswith("itinerary: ")]
        warnings = [f"itinerary: {warning}" for warning in result["warnings"]]
        return {"itinerary": result, "warnings": kept + warnings}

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
                transport.road if transport else None,
            ),
        )
        done = state.get("revisions", [])
        revision = None
        if len(done) < MAX_REVISIONS and not state.get("hand_edited"):
            revision = choose_revision(
                trip,
                report,
                planned.violations if planned else (),
                activities,
                days,
                unavailable={Target(r["target"]) for r in done}
                | {Target(name) for name in disabled if name in set(Target)}
                # There is no fare to search for when the group rides there.
                | ({Target.TRANSPORT} if by_motorbike(trip) else set()),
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
            excluded = state.get("removed", []) + [
                r["drop_activity"] for r in done if r["drop_activity"]
            ]
            result = await plan_days(state, excluded)
            if result["data"] is not None:  # keep the old days if planning them again fails
                update["itinerary"] = result
            return update

        trip = TripRequirements.model_validate(state["requirements"])
        language = state.get("language", "vi")
        tag = f"c{state.get('changes', 0)}r{len(done)}"  # keeps source ids unique
        try:
            if revision.target is Target.ACCOMMODATION:
                stays = await AccommodationAgent(llm, search).run(
                    trip, language=language, max_price_per_night=revision.max_price
                )
                update["accommodation"] = merge_results(
                    state["accommodation"], stays.model_dump(mode="json"), "stays", tag
                )
            else:
                fares = await TransportAgent(llm, search, maps).run(
                    trip, language=language, max_fare=revision.max_price
                )
                update["transport"] = merge_results(
                    state["transport"], fares.model_dump(mode="json"), "options", tag
                )
        except Exception as error:  # a failed revision leaves what we had
            why = f"review: looking again at {revision.target} stopped with {type(error).__name__}"
            update["warnings"] = [*state["warnings"], why]
        return update

    def after_review(state: TravelState) -> str:
        if state.get("next_revision"):
            return "revise"
        if state["itinerary"]["data"] is not None:
            return "save_draft"
        # Planning failed: nothing new to save, but an earlier version can still be decided.
        return "approval" if state.get("version") else END

    async def save_draft(state: TravelState, config: RunnableConfig) -> TravelState:
        # The same number is computed if this step runs again, and the store keeps the first.
        version = state.get("version", 0) + 1
        content = {
            key: state.get(key)
            for key in ("requirements", "itinerary", "budget", "transport", "accommodation",
                        "activities", "warnings")
        }  # fmt: skip
        await store.save_draft(
            uuid.UUID(state["user_id"]),
            config["configurable"]["thread_id"],
            version,
            content,
            state.get("change_note"),
        )
        return {"version": version, "version_status": "draft"}

    async def approval(state: TravelState, config: RunnableConfig) -> TravelState:
        answer = interrupt({"version": state["version"]})  # pauses until the organizer decides
        decision = Decision.model_validate(answer)
        if decision.action in (Action.CHANGE, Action.EDIT):
            return {"change": decision.model_dump(mode="json")}
        status = "approved" if decision.action is Action.APPROVE else "rejected"
        await store.decide(
            uuid.UUID(state["user_id"]),
            config["configurable"]["thread_id"],
            state["version"],
            status,
        )
        return {"version_status": status, "change": None}

    async def replan(state: TravelState) -> TravelState:
        decision = Decision.model_validate(state["change"])
        old = TripRequirements.model_validate(state["requirements"])
        language = state.get("language", "vi")
        new, notes, problems = old, [], []
        update: TravelState = {
            "change": None,
            "changes": state.get("changes", 0) + 1,
            "hand_edited": False,
        }

        if decision.text is not None:
            draft = state.get("draft") or draft_from(old, language).model_dump(mode="json")
            read = await extract_requirements(
                llm,
                decision.text,
                today=date.fromisoformat(state["today"]),
                previous=Extraction(TripDraft.model_validate(draft), None),
            )
            if read.requirements is None:
                problems.append(f"the change was not applied: {read.question}")
            else:
                # The request in words carries no prices or times, so keep the ones already entered.
                kept = ("motorbike", "departure_time", "return_time")
                new = read.requirements.model_copy(update={k: getattr(old, k) for k in kept})
                update["draft"] = read.draft.model_dump(mode="json")
        entered = ("motorbike", "departure_time", "return_time")
        new = new.model_copy(
            update={k: v for k in entered if (v := getattr(decision, k)) is not None}
        )
        if new != old:
            update["requirements"] = new.model_dump(mode="json")
            notes += [f"changed {name}" for name in changed_fields(old, new)]

        removed = list(state.get("removed", []))
        known = {fold(a.name): a.name for a in _activities(state)}
        for name in decision.remove:
            match = known.get(fold(name))
            if match is None:
                problems.append(f"there is no activity called {name}")
            elif match not in removed:
                removed.append(match)
                notes.append(f"removed {match}")

        stale = agents_to_rerun(old, new)
        if stale:
            trip_state: TravelState = {**state, "requirements": new.model_dump(mode="json")}
            for partial in await asyncio.gather(*(agent_step(n)(trip_state) for n in stale)):
                update |= partial

        if new != old:  # otherwise the paid searches already tried are not repeated
            update["revisions"] = []
        results: dict[str, Any] = {**state, **update}
        warnings = _warnings(results)
        warnings += [f"itinerary: {w}" for w in results["itinerary"]["warnings"]]
        update |= {
            "removed": removed,
            "next_revision": None,
            "change_note": "; ".join(notes) or None,
            "warnings": warnings + [f"change: {p}" for p in problems],
            "replan_days": removed != state.get("removed", []) or needs_new_days(old, new),
        }
        return update

    async def edit(state: TravelState) -> TravelState:
        decision = Decision.model_validate(state["change"])
        assert decision.days is not None  # noqa: S101 - the decision was validated
        trip = TripRequirements.model_validate(state["requirements"])
        update: TravelState = {
            "change": None,
            "change_note": None,
            "edits": state.get("edits", 0) + 1,
        }
        kept = [w for w in state["warnings"] if not w.startswith(("itinerary: ", "change: "))]
        if len(decision.days) != trip.duration_days:
            why = "change: the edit does not match the number of days"
            return {**update, "warnings": [*kept, why]}
        before = AgentResult[ItineraryData].model_validate(state["itinerary"]).data
        if before and _arranged(before) == _wanted(decision):
            return update  # nothing moved, so the same version is still on offer
        try:
            visits, added, problems = await resolve_visits(
                decision.days, _activities(state), trip.destination, maps
            )
            activities = with_places(state["activities"], added)
            all_found = _activities({**state, "activities": activities})
            transport = AgentResult[TransportData].model_validate(state["transport"]).data
            done = await ItineraryAgent(llm, maps).arrange(
                trip, visits, all_found, transport.road if transport else None
            )
        except Exception as error:  # the version on offer must survive a fault
            why = f"change: editing stopped with {type(error).__name__}"
            return {**update, "warnings": [*kept, why]}
        result = done.model_dump(mode="json")
        planned = {v.name for day in (done.data.days if done.data else ()) for v in day.items}
        # What was taken out stays out if the days are ever planned again.
        dropped = [name for name in _visited(before) if name not in planned] if before else []
        removed = [n for n in state.get("removed", []) if n not in planned]
        results: dict[str, Any] = {**state, "activities": activities}
        warnings = [w for w in kept if not w.startswith("budget: ")]
        warnings = [w for w in warnings if w not in _warnings(results)]
        return {
            **update,
            "activities": activities,
            "itinerary": result,
            "removed": list(dict.fromkeys(removed + dropped)),
            "revisions": state.get("revisions", []),
            "hand_edited": True,
            "next_revision": None,
            "change_note": "edited the schedule",
            "warnings": _warnings(results)
            + warnings
            + [f"itinerary: {w}" for w in result["warnings"]]
            + [f"change: {p}" for p in problems],
        }

    def after_edit(state: TravelState) -> str:
        return "review" if state.get("change_note") else "approval"

    def after_replan(state: TravelState) -> str:
        if not state.get("change_note"):
            return "approval"  # nothing changed, so the same version is still on offer
        return "itinerary" if state.get("replan_days") else "review"

    def after_approval(state: TravelState) -> str:
        change = state.get("change")
        if not change:
            return END
        return "edit" if change["action"] == Action.EDIT else "replan"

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
    builder.add_node("save_draft", save_draft)
    builder.add_node("approval", approval)
    builder.add_node("replan", replan)
    builder.add_node("edit", edit)
    builder.add_edge(START, "extract")
    builder.add_conditional_edges("extract", after_extract, ["ask_user", *AGENTS, END])
    builder.add_edge("ask_user", "extract")
    builder.add_edge(list(AGENTS), "combine")  # waits for all four
    builder.add_edge("combine", "itinerary")
    builder.add_edge("itinerary", "review")
    builder.add_conditional_edges("review", after_review, ["revise", "save_draft", "approval", END])
    builder.add_edge("revise", "review")
    builder.add_edge("save_draft", "approval")
    builder.add_conditional_edges("approval", after_approval, ["replan", "edit", END])
    builder.add_conditional_edges("replan", after_replan, ["approval", "itinerary", "review"])
    builder.add_conditional_edges("edit", after_edit, ["approval", "review"])
    return builder.compile(checkpointer=checkpointer)
