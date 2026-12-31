"""What was spent, and who did what. Neither holds personal data: only ids, times and amounts."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from travelmind.db.models import AuditEvent, SpendEntry


@dataclass(frozen=True)
class Audit:
    at: datetime
    user_id: uuid.UUID | None
    action: str
    subject: str | None


class Records:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def add_spend(self, user_id: uuid.UUID, amount_usd: Decimal, *, at: datetime) -> None:
        if amount_usd <= 0:
            return
        async with self._engine.begin() as db:
            await db.execute(
                insert(SpendEntry).values(user_id=user_id, amount_usd=amount_usd, created_at=at)
            )

    async def spent_since(self, user_id: uuid.UUID, since: datetime) -> Decimal:
        query = select(func.sum(SpendEntry.amount_usd)).where(
            SpendEntry.user_id == user_id, SpendEntry.created_at > since
        )
        async with self._engine.connect() as db:
            return (await db.execute(query)).scalar() or Decimal(0)

    async def log(
        self, action: str, user_id: uuid.UUID | None = None, subject: str | None = None
    ) -> None:
        """`subject` is the id of a plan or trip, never anything the user wrote."""
        async with self._engine.begin() as db:
            await db.execute(
                insert(AuditEvent).values(action=action, user_id=user_id, subject=subject)
            )

    async def recent(self, limit: int = 50) -> list[Audit]:
        query = (
            select(AuditEvent.created_at, AuditEvent.user_id, AuditEvent.action, AuditEvent.subject)
            .order_by(AuditEvent.id.desc())
            .limit(limit)
        )
        async with self._engine.connect() as db:
            rows = (await db.execute(query)).all()
        return [Audit(*row) for row in rows]
