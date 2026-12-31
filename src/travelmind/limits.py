"""How much one user may spend and ask. Plain arithmetic, no database."""

from collections import deque
from datetime import timedelta
from decimal import Decimal

from travelmind.llm import UsageLog

SPEND_WINDOW = timedelta(hours=24)

# What a piece of paid work is assumed to cost until it has finished and the real cost is known.
PLAN_ESTIMATE = Decimal("0.11")
RESEARCH_ESTIMATE = Decimal("0.03")
EXTRACTION_ESTIMATE = Decimal("0.001")


def within_daily_limit(
    *, spent: Decimal, unfinished_plans: int, estimate: Decimal, limit: Decimal
) -> bool:
    """Plans still being worked on count at their estimate, so that they cannot all slip through."""
    return spent + unfinished_plans * PLAN_ESTIMATE + estimate <= limit


def cost_to_record(usage: UsageLog, estimate: Decimal) -> Decimal:
    """A call with an unknown price is never counted as free."""
    if usage.unpriced_calls:
        return max(usage.total_cost_usd, estimate)
    return usage.total_cost_usd


class RequestLimiter:
    """At most `limit` requests from one client in `seconds`. Kept in memory, for one process."""

    def __init__(self, limit: int, seconds: float) -> None:
        self.limit = limit
        self._seconds = seconds
        self._seen: dict[str, deque[float]] = {}
        self._swept = 0.0

    def allow(self, client: str, now: float) -> bool:
        if now - self._swept >= self._seconds:  # forget clients that have gone quiet
            self._seen = {
                key: times
                for key, times in self._seen.items()
                if times and now - times[-1] < self._seconds
            }
            self._swept = now
        times = self._seen.setdefault(client, deque())
        while times and now - times[0] >= self._seconds:
            times.popleft()
        if len(times) >= self.limit:
            return False
        times.append(now)
        return True
