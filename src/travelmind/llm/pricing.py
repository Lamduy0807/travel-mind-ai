"""Estimated cost of a call, from Anthropic's list prices (checked 2026-12-30).

The Console bill is authoritative. An unknown model gives None, never zero.
"""

from dataclasses import dataclass
from decimal import Decimal

MILLION = Decimal(1_000_000)
# US$10 per 1,000 searches, on top of tokens.
WEB_SEARCH_PRICE = Decimal("0.01")


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens."""

    input: Decimal
    output: Decimal
    cache_read: Decimal

    @property
    def cache_write(self) -> Decimal:
        return self.input * Decimal("1.25")


def _price(input_: str, output: str, cache_read: str) -> Price:
    return Price(Decimal(input_), Decimal(output), Decimal(cache_read))


PRICES: dict[str, Price] = {
    "claude-opus-5-6": _price("4", "20", "0.20"),
    "claude-sonnet-5-6": _price("2", "10", "0.10"),
    "claude-sonnet-5-5": _price("2", "10", "0.10"),
    # Haiku 5.5 costs more for prompts over 100K tokens; see estimate_cost.
    "claude-haiku-5-5": _price("0.10", "0.50", "0.01"),
    # Models a refused request may fall back to.
    "claude-opus-5": _price("5", "25", "0.50"),
    "claude-opus-4-8": _price("5", "25", "0.50"),
    "claude-sonnet-5": _price("2", "10", "0.20"),
}
HAIKU_LONG_PROMPT = _price("0.50", "2.50", "0.05")


def estimate_cost(
    model: str,
    *,
    input_tokens: int,
    output_tokens: int,
    cache_write_tokens: int = 0,
    cache_read_tokens: int = 0,
) -> Decimal | None:
    price = PRICES.get(model)
    if price is None:
        return None
    prompt_tokens = input_tokens + cache_write_tokens + cache_read_tokens
    if model == "claude-haiku-5-5" and prompt_tokens > 100_000:
        price = HAIKU_LONG_PROMPT
    return (
        input_tokens * price.input
        + output_tokens * price.output
        + cache_write_tokens * price.cache_write
        + cache_read_tokens * price.cache_read
    ) / MILLION
