"""Stores itinerary versions. Every query is limited to one user."""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import URL, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import create_async_engine

from travelmind.db.models import ItineraryVersion

_TABLE = ItineraryVersion


@dataclass(frozen=True)
class StoredVersion:
    version: int
    status: str
    change: str | None
    content: dict[str, Any]


class ItineraryStore:
    def __init__(self, url: URL) -> None:
        self._engine = create_async_engine(url)

    async def close(self) -> None:
        await self._engine.dispose()

    async def save_draft(
        self,
        user_id: uuid.UUID,
        run_id: str,
        version: int,
        content: dict[str, Any],
        change: str | None,
    ) -> None:
        """Saving the same version twice, as after a crash, keeps the first."""
        statement = insert(_TABLE).values(
            id=uuid.uuid4(),
            user_id=user_id,
            run_id=run_id,
            version=version,
            status="draft",
            change=change[:500] if change else None,
            content=content,
        )
        async with self._engine.begin() as connection:
            await connection.execute(
                statement.on_conflict_do_nothing(index_elements=["run_id", "version"])
            )

    async def decide(self, user_id: uuid.UUID, run_id: str, version: int, status: str) -> None:
        """Only a draft can be approved or rejected."""
        async with self._engine.begin() as connection:
            await connection.execute(
                update(_TABLE)
                .where(
                    _TABLE.user_id == user_id,
                    _TABLE.run_id == run_id,
                    _TABLE.version == version,
                    _TABLE.status == "draft",
                )
                .values(status=status, decided_at=func.now())
            )

    async def versions(self, user_id: uuid.UUID, run_id: str) -> list[StoredVersion]:
        query = (
            select(_TABLE.version, _TABLE.status, _TABLE.change, _TABLE.content)
            .where(_TABLE.user_id == user_id, _TABLE.run_id == run_id)
            .order_by(_TABLE.version)
        )
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).all()
        return [StoredVersion(r.version, r.status, r.change, r.content) for r in rows]
