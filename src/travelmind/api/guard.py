"""The daily spending limit: checked before paid work starts, recorded after it."""

import asyncio
import uuid
from collections import defaultdict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import HTTPException, Request

from travelmind.db.jobs import JobStore
from travelmind.db.records import Records
from travelmind.limits import SPEND_WINDOW, cost_to_record, within_daily_limit
from travelmind.llm import UsageLog

LIMIT_REACHED = "the daily spending limit is reached; try again later"


class SpendGuard:
    def __init__(self, records: Records, jobs: JobStore, limit_usd: Decimal) -> None:
        self._records = records
        self._jobs = jobs
        self._limit = limit_usd
        # One at a time for each user, so that two requests cannot both take the last of the money.
        self._locks: defaultdict[uuid.UUID, asyncio.Lock] = defaultdict(asyncio.Lock)

    @asynccontextmanager
    async def allow(
        self, user_id: uuid.UUID, estimate: Decimal, usage: UsageLog | None = None
    ) -> AsyncIterator[None]:
        """`usage` is for work done in this request; a worker records the cost of a queued plan."""
        async with self._locks[user_id]:
            now = datetime.now(UTC)
            within = within_daily_limit(
                spent=await self._records.spent_since(user_id, now - SPEND_WINDOW),
                unfinished_plans=await self._jobs.active_count(user_id),
                estimate=estimate,
                limit=self._limit,
            )
            if not within:
                await self._records.log("limit_reached", user_id)
                raise HTTPException(429, LIMIT_REACHED)
            try:
                yield
            finally:
                if usage is not None:
                    cost = cost_to_record(usage, estimate)
                    await self._records.add_spend(user_id, cost, at=datetime.now(UTC))


def get_guard(request: Request) -> SpendGuard:
    guard: SpendGuard = request.app.state.guard
    return guard


def get_records(request: Request) -> Records:
    records: Records = request.app.state.records
    return records
