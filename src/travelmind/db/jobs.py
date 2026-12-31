"""Planning jobs and their progress. The database, not the queue, says what still has to be done."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import and_, func, insert, literal, or_, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from travelmind.db.models import PlanEvent, PlanJob, SpendEntry

# A running job reports every HEARTBEAT; one silent for STALE_RUNNING has lost its worker.
HEARTBEAT = timedelta(seconds=30)
STALE_RUNNING = timedelta(seconds=120)
STALE_QUEUED = timedelta(seconds=30)  # its message may never have reached the queue


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_ANSWER = "waiting_answer"
    WAITING_APPROVAL = "waiting_approval"
    DONE = "done"
    FAILED = "failed"


ACTIVE = (JobStatus.QUEUED, JobStatus.RUNNING)


@dataclass(frozen=True)
class Job:
    run_id: str
    user_id: uuid.UUID
    status: JobStatus
    command: dict[str, Any] | None
    snapshot: dict[str, Any] | None
    error: str | None
    attempts: int
    cost_usd: Decimal | None


@dataclass(frozen=True)
class Listed:
    """What a list shows of one plan: not the words asked, nor the whole result."""

    run_id: str
    status: JobStatus
    created_at: datetime
    requirements: dict[str, Any] | None
    version: int | None
    version_status: str | None


@dataclass(frozen=True)
class Event:
    id: int
    step: str
    status: str


def _job(row: Any) -> Job:
    return Job(
        run_id=row.run_id,
        user_id=row.user_id,
        status=JobStatus(row.status),
        command=row.command,
        snapshot=row.snapshot,
        error=row.error,
        attempts=row.attempts,
        cost_usd=row.cost_usd,
    )


class JobStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def create(self, user_id: uuid.UUID, run_id: str, command: dict[str, Any]) -> None:
        async with self._engine.begin() as db:
            await db.execute(
                insert(PlanJob).values(
                    run_id=run_id,
                    user_id=user_id,
                    status=JobStatus.QUEUED,
                    command=command,
                    attempts=0,
                )
            )

    async def get(self, user_id: uuid.UUID, run_id: str) -> Job | None:
        query = select(PlanJob.__table__).where(
            PlanJob.run_id == run_id, PlanJob.user_id == user_id
        )
        async with self._engine.connect() as db:
            row = (await db.execute(query)).first()
        return _job(row) if row else None

    async def recent(self, user_id: uuid.UUID, *, limit: int) -> list[Listed]:
        """The user's own plans, newest first."""
        query = (
            select(
                PlanJob.run_id,
                PlanJob.status,
                PlanJob.created_at,
                PlanJob.snapshot["requirements"].label("requirements"),
                PlanJob.snapshot["version"].label("version"),
                PlanJob.snapshot["version_status"].label("version_status"),
            )
            .where(PlanJob.user_id == user_id)
            .order_by(PlanJob.created_at.desc(), PlanJob.run_id)
            .limit(limit)
        )
        async with self._engine.connect() as db:
            rows = (await db.execute(query)).all()
        return [
            Listed(
                run_id=r.run_id,
                status=JobStatus(r.status),
                created_at=r.created_at,
                requirements=r.requirements,
                version=r.version,
                version_status=r.version_status,
            )
            for r in rows
        ]

    async def active_count(self, user_id: uuid.UUID) -> int:
        query = select(func.count()).where(PlanJob.user_id == user_id, PlanJob.status.in_(ACTIVE))
        async with self._engine.connect() as db:
            return int((await db.execute(query)).scalar_one())

    async def submit(
        self,
        user_id: uuid.UUID,
        run_id: str,
        *,
        expected: JobStatus,
        command: dict[str, Any] | None = None,
    ) -> bool:
        """Queue more work, only from the expected status, so two requests cannot both win.

        Without a command the stored one is run again.
        """
        values: dict[str, Any] = {
            "status": JobStatus.QUEUED,
            "error": None,
            "attempts": 0,
            "updated_at": func.now(),
        }
        if command is not None:
            values["command"] = command
        statement = (
            update(PlanJob)
            .where(
                PlanJob.run_id == run_id,
                PlanJob.user_id == user_id,
                PlanJob.status == expected,
            )
            .values(values)
        )
        async with self._engine.begin() as db:
            return (await db.execute(statement)).rowcount == 1

    async def claim(self, run_id: str) -> Job | None:
        """Take a job to work on. A second delivery of the same message gets nothing."""
        statement = (
            update(PlanJob)
            .where(
                PlanJob.run_id == run_id,
                or_(
                    PlanJob.status == JobStatus.QUEUED,
                    and_(
                        PlanJob.status == JobStatus.RUNNING,
                        PlanJob.updated_at < func.now() - STALE_RUNNING,
                    ),
                ),
            )
            .values(status=JobStatus.RUNNING, attempts=PlanJob.attempts + 1, updated_at=func.now())
            .returning(*PlanJob.__table__.columns)
        )
        async with self._engine.begin() as db:
            row = (await db.execute(statement)).first()
        return _job(row) if row else None

    async def heartbeat(self, run_id: str) -> None:
        async with self._engine.begin() as db:
            await db.execute(
                update(PlanJob).where(PlanJob.run_id == run_id).values(updated_at=func.now())
            )

    async def finish(
        self,
        run_id: str,
        status: JobStatus,
        *,
        snapshot: dict[str, Any] | None = None,
        error: str | None = None,
        cost_usd: Decimal | None = None,
    ) -> None:
        """A successful job forgets its command; a failed one keeps it for a retry."""
        values: dict[str, Any] = {"status": status, "error": error, "updated_at": func.now()}
        if status is not JobStatus.FAILED:
            values["command"] = None
        if snapshot is not None:
            values["snapshot"] = snapshot
        if cost_usd is not None:
            values["cost_usd"] = func.coalesce(PlanJob.cost_usd, 0) + cost_usd
        async with self._engine.begin() as db:
            await db.execute(update(PlanJob).where(PlanJob.run_id == run_id).values(values))
            if cost_usd:  # counts towards the owner's daily limit
                owner = select(
                    PlanJob.user_id, literal(cost_usd, SpendEntry.amount_usd.type)
                ).where(PlanJob.run_id == run_id)
                await db.execute(insert(SpendEntry).from_select(["user_id", "amount_usd"], owner))

    async def take_stale(self) -> list[str]:
        """Jobs whose message or worker was lost.

        A queued one is marked as seen, so it is not sent again at once. A running one keeps its old
        time, so that claim() still sees it as abandoned.
        """
        requeue = (
            update(PlanJob)
            .where(
                PlanJob.status == JobStatus.QUEUED,
                PlanJob.updated_at < func.now() - STALE_QUEUED,
            )
            .values(updated_at=func.now())
            .returning(PlanJob.run_id)
        )
        abandoned = select(PlanJob.run_id).where(
            PlanJob.status == JobStatus.RUNNING,
            PlanJob.updated_at < func.now() - STALE_RUNNING,
        )
        async with self._engine.begin() as db:
            lost = list((await db.execute(abandoned)).scalars())
            waiting = list((await db.execute(requeue)).scalars())
        return lost + waiting

    async def add_event(self, run_id: str, step: str, status: str) -> None:
        async with self._engine.begin() as db:
            await db.execute(insert(PlanEvent).values(run_id=run_id, step=step, status=status))

    async def events(self, user_id: uuid.UUID, run_id: str, *, after: int = 0) -> list[Event]:
        query = (
            select(PlanEvent.id, PlanEvent.step, PlanEvent.status)
            .join(PlanJob, PlanJob.run_id == PlanEvent.run_id)
            .where(PlanEvent.run_id == run_id, PlanJob.user_id == user_id, PlanEvent.id > after)
            .order_by(PlanEvent.id)
        )
        async with self._engine.connect() as db:
            rows = (await db.execute(query)).all()
        return [Event(r.id, r.step, r.status) for r in rows]
