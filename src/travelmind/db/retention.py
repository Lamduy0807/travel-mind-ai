"""Deleting data: what a user asks to remove, and what has been kept long enough.

Trips and plans stay until their owner deletes them. Run records and sources are kept for 90 days,
the audit log for a year.
"""

import uuid
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, select, text, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from travelmind.db.jobs import ACTIVE, JobStatus
from travelmind.db.models import (
    AgentRun,
    AuditEvent,
    ItineraryVersion,
    PlanEvent,
    PlanJob,
    SpendEntry,
    Trip,
    UserSession,
)

RUN_RECORDS = timedelta(days=90)
AUDIT_LOG = timedelta(days=365)
LEFT_TOO_LONG = "it was left too long; start a new plan"

# LangGraph creates these itself, so there are no models for them.
_CHECKPOINTS = (
    text("DELETE FROM checkpoints WHERE thread_id = :id"),
    text("DELETE FROM checkpoint_blobs WHERE thread_id = :id"),
    text("DELETE FROM checkpoint_writes WHERE thread_id = :id"),
)


async def _delete_checkpoints(db: AsyncConnection, run_ids: list[str]) -> None:
    if not run_ids or await db.scalar(text("SELECT to_regclass('checkpoints')")) is None:
        return  # no worker has run yet
    for statement in _CHECKPOINTS:
        await db.execute(statement, [{"id": run_id} for run_id in run_ids])


async def delete_plan(engine: AsyncEngine, user_id: uuid.UUID, run_id: str) -> bool:
    """Removes a plan and all saved for it. False if it is being worked on or is not there."""
    async with engine.begin() as db:
        removed = await db.execute(
            delete(PlanJob).where(
                PlanJob.run_id == run_id,
                PlanJob.user_id == user_id,
                PlanJob.status.not_in(ACTIVE),
            )
        )
        if removed.rowcount != 1:
            return False
        await db.execute(delete(ItineraryVersion).where(ItineraryVersion.run_id == run_id))
        await _delete_checkpoints(db, [run_id])
    return True


async def delete_trip(engine: AsyncEngine, user_id: uuid.UUID, trip_id: uuid.UUID) -> bool:
    """Its run records and sources go with it."""
    async with engine.begin() as db:
        removed = await db.execute(delete(Trip).where(Trip.id == trip_id, Trip.user_id == user_id))
        return removed.rowcount == 1


def _delete_old_files(folder: Path, before: datetime) -> int:
    old = [path for path in folder.glob("*.json") if path.stat().st_mtime < before.timestamp()]
    for path in old:
        path.unlink(missing_ok=True)
    return len(old)


async def purge(engine: AsyncEngine, *, now: datetime, cache_dir: Path | None) -> dict[str, int]:
    """Removes what has been kept long enough. Safe to repeat. Returns how much of each went."""
    old = now - RUN_RECORDS
    removals = {
        "run records": delete(AgentRun).where(AgentRun.created_at < old),
        "progress steps": delete(PlanEvent).where(PlanEvent.created_at < old),
        "spending entries": delete(SpendEntry).where(SpendEntry.created_at < old),
        "audit events": delete(AuditEvent).where(AuditEvent.created_at < now - AUDIT_LOG),
        "ended sessions": delete(UserSession).where(UserSession.expires_at <= now),
    }
    gone: dict[str, int] = {}
    async with engine.begin() as db:
        for name, statement in removals.items():
            result: CursorResult[tuple[()]] = await db.execute(statement)
            gone[name] = result.rowcount

        # The saved workflow state of an old plan holds the user's words and the pages read.
        untouched = select(PlanJob.run_id).where(
            PlanJob.updated_at < old, PlanJob.status.not_in(ACTIVE)
        )
        await _delete_checkpoints(db, list(await db.scalars(untouched)))
        await db.execute(
            update(PlanJob)
            .where(
                PlanJob.updated_at < old,
                PlanJob.status.in_((JobStatus.WAITING_ANSWER, JobStatus.WAITING_APPROVAL)),
            )
            .values(status=JobStatus.FAILED, error=LEFT_TOO_LONG, command=None)
        )
    if cache_dir is not None:
        gone["cached map replies"] = _delete_old_files(cache_dir, old)
    return gone
