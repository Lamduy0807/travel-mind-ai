"""Runs one job. Safe to repeat: finished workflow steps and applied decisions are not redone."""

import asyncio
import logging
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import date
from typing import Any

from travelmind.contracts import TripRequirements
from travelmind.db.jobs import HEARTBEAT, Job, JobStatus, JobStore
from travelmind.limits import PLAN_ESTIMATE, cost_to_record
from travelmind.llm import UsageLog
from travelmind.orchestration import Decision, TripWorkflow, WorkflowError, WorkflowOutcome

MAX_ATTEMPTS = 3
SNAPSHOT_KEYS = (
    "questions_asked",
    "changes",
    "edits",
    "version",
    "version_status",
    "requirements",
    "research",
    "transport",
    "accommodation",
    "activities",
    "itinerary",
    "budget",
    "revisions",
    "warnings",
    "failed_agents",
)

logger = logging.getLogger(__name__)


@dataclass
class Run:
    """The workflow for one job, and what its model calls cost."""

    workflow: TripWorkflow
    usage: UsageLog | None = None


def snapshot(outcome: WorkflowOutcome) -> dict[str, Any]:
    """What the API shows. The request's text and the draft are left out."""
    state: dict[str, Any] = dict(outcome.state)
    shown = {key: state[key] for key in SNAPSHOT_KEYS if key in state}
    return shown | {"question": outcome.question}


def _status(outcome: WorkflowOutcome) -> JobStatus:
    if outcome.question is not None:
        return JobStatus.WAITING_ANSWER
    if outcome.awaiting_version is not None:
        return JobStatus.WAITING_APPROVAL
    return JobStatus.DONE


async def _apply(workflow: TripWorkflow, job: Job, today: date, jobs: JobStore) -> WorkflowOutcome:
    command = job.command or {"type": "continue"}
    run_id = job.run_id

    async def on_step(step: str, status: str) -> None:
        await jobs.add_event(run_id, step, status)

    try:
        current = await workflow.outcome(run_id)
    except WorkflowError:
        current = None
    if current is None:
        if command["type"] != "start":
            raise WorkflowError("there is no saved run to continue")
        requirements = command.get("requirements")
        return await workflow.start(
            run_id,
            today=today,
            text=command.get("text"),
            requirements=TripRequirements.model_validate(requirements) if requirements else None,
            language=command.get("language", "vi"),
            on_step=on_step,
        )

    # `expect` stops a repeated job from answering or deciding something newer.
    asked = current.state.get("questions_asked", 0)
    if command["type"] == "answer" and current.question is not None and asked == command["expect"]:
        return await workflow.resume(run_id, answer=command["answer"], on_step=on_step)
    if command["type"] == "decision" and current.awaiting_version == command["expect"]:
        decision = Decision.model_validate(command["decision"])
        return await workflow.resume(run_id, decision=decision, on_step=on_step)

    waiting = current.question is not None or current.awaiting_version is not None
    if waiting or current.next_step is None:
        return current
    return await workflow.resume(run_id, on_step=on_step)


async def _keep_alive(jobs: JobStore, run_id: str) -> None:
    while True:
        await asyncio.sleep(HEARTBEAT.total_seconds())
        with suppress(Exception):  # a missed beat must not stop the job
            await jobs.heartbeat(run_id)


async def execute_job(
    run_id: str, *, jobs: JobStore, make_run: Callable[[Job], Run], today: date
) -> None:
    job = await jobs.claim(run_id)
    if job is None:
        return  # already done, or another worker has it
    if job.attempts > MAX_ATTEMPTS:
        await jobs.finish(run_id, JobStatus.FAILED, error="it kept stopping before finishing")
        return

    run = make_run(job)
    beat = asyncio.create_task(_keep_alive(jobs, run_id))
    status, shown, error = JobStatus.FAILED, None, None
    try:
        outcome = await _apply(run.workflow, job, today, jobs)
        status, shown = _status(outcome), snapshot(outcome)
    except WorkflowError as failure:
        error = str(failure)
    except Exception as failure:
        # Only the kind of error: its message could repeat page text or user data.
        error = f"it stopped with {type(failure).__name__}"
        logger.error("job %s: %s", run_id, type(failure).__name__)
    finally:
        beat.cancel()
    cost = cost_to_record(run.usage, PLAN_ESTIMATE) if run.usage else None
    await jobs.finish(run_id, status, snapshot=shown, error=error, cost_usd=cost)
