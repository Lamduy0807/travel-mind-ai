"""Token and cost records. They never contain prompts or replies."""

import logging
from dataclasses import dataclass, field
from decimal import Decimal

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CallRecord:
    purpose: str
    model: str
    outcome: str
    duration_ms: int
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    cost_usd: Decimal | None = None
    request_id: str | None = None
    web_searches: int = 0


@dataclass
class UsageLog:
    records: list[CallRecord] = field(default_factory=list)

    def add(self, record: CallRecord) -> None:
        self.records.append(record)
        logger.info(
            "llm call purpose=%s model=%s outcome=%s in=%d out=%d cost_usd=%s ms=%d request_id=%s",
            record.purpose,
            record.model,
            record.outcome,
            record.input_tokens,
            record.output_tokens,
            record.cost_usd,
            record.duration_ms,
            record.request_id,
        )

    @property
    def total_cost_usd(self) -> Decimal:
        """Sum of the known costs. Check unpriced_calls before trusting it."""
        return sum((r.cost_usd for r in self.records if r.cost_usd is not None), Decimal(0))

    @property
    def unpriced_calls(self) -> int:
        return sum(r.cost_usd is None for r in self.records)
