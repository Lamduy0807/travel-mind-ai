"""Start and resume planning runs. Each finished step is saved under the run id."""

import asyncio
from collections.abc import AsyncIterator, Collection, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date
from typing import Any, cast

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command
from sqlalchemy import URL

from travelmind.contracts import TripRequirements
from travelmind.llm import LLMClient, LLMError
from travelmind.orchestration.graph import AGENTS, build_graph
from travelmind.orchestration.state import TravelState
from travelmind.tools import SearchProvider
from travelmind.tools.maps import MapProvider

TIMEOUT_SECONDS = 600  # the agents, the itinerary and up to two revisions


class WorkflowError(Exception):
    """A run could not be started or continued. Finished steps stay saved."""


@dataclass(frozen=True)
class WorkflowOutcome:
    state: TravelState
    # The step still to run; None when the run has finished.
    next_step: str | None
    # Set when the run waits for the user to answer.
    question: str | None = None


@asynccontextmanager
async def open_checkpointer(url: URL) -> AsyncIterator[AsyncPostgresSaver]:
    """Checkpoint tables belong to LangGraph, which creates them itself (not Alembic)."""
    address = url.set(drivername="postgresql").render_as_string(hide_password=False)
    async with AsyncPostgresSaver.from_conn_string(address) as saver:
        await saver.setup()
        yield saver


class TripWorkflow:
    def __init__(
        self,
        llm: LLMClient,
        search: SearchProvider,
        maps: MapProvider,
        checkpointer: BaseCheckpointSaver[Any],
        *,
        disabled: Collection[str] = (),
        timeout_seconds: float = TIMEOUT_SECONDS,
    ) -> None:
        unknown = set(disabled) - set(AGENTS)
        if unknown:
            raise WorkflowError(f"unknown agent(s): {', '.join(sorted(unknown))}")
        self._graph = build_graph(llm, search, maps, checkpointer, disabled=disabled)
        self._timeout = timeout_seconds

    async def start(
        self,
        run_id: str,
        *,
        today: date,
        text: str | None = None,
        requirements: TripRequirements | None = None,
        language: str = "vi",
        pause_before: Sequence[str] = (),
    ) -> WorkflowOutcome:
        if (text is None) == (requirements is None):
            raise WorkflowError("give exactly one of text or requirements")
        if (await self._graph.aget_state(_config(run_id))).values:
            raise WorkflowError(f"run {run_id} already exists; resume it instead")
        state: TravelState = {"today": today.isoformat(), "language": language}
        if requirements is not None:
            state["requirements"] = requirements.model_dump(mode="json")
        else:
            assert text is not None  # noqa: S101 - checked above
            state["text"] = text
        return await self._advance(run_id, state, pause_before)

    async def resume(
        self, run_id: str, *, answer: str | None = None, pause_before: Sequence[str] = ()
    ) -> WorkflowOutcome:
        current = await self.outcome(run_id)
        if current.question is not None:
            if answer is None:
                return current  # still waiting; nothing to run
            return await self._advance(run_id, Command(resume=answer), pause_before)
        if answer is not None:
            raise WorkflowError("this run is not waiting for an answer")
        if current.next_step is None:
            return current
        return await self._advance(run_id, None, pause_before)

    async def outcome(self, run_id: str) -> WorkflowOutcome:
        snapshot = await self._graph.aget_state(_config(run_id))
        if not snapshot.values:
            raise WorkflowError(f"unknown run {run_id}")
        questions = [i.value for task in snapshot.tasks for i in task.interrupts]
        return WorkflowOutcome(
            state=cast(TravelState, snapshot.values),
            next_step=snapshot.next[0] if snapshot.next else None,
            question=str(questions[0]) if questions else None,
        )

    async def _advance(
        self, run_id: str, step_input: Any, pause_before: Sequence[str]
    ) -> WorkflowOutcome:
        try:
            async with asyncio.timeout(self._timeout):
                await self._graph.ainvoke(
                    step_input,
                    _config(run_id),
                    interrupt_before=list(pause_before),
                    durability="sync",  # a step is saved before the next one starts
                )
        except LLMError as error:
            raise WorkflowError(str(error)) from error
        except TimeoutError as error:
            raise WorkflowError("the workflow timed out") from error
        return await self.outcome(run_id)


def _config(run_id: str) -> RunnableConfig:
    return {"configurable": {"thread_id": run_id}, "recursion_limit": 20}
