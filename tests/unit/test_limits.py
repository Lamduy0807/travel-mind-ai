from decimal import Decimal

from travelmind.limits import RequestLimiter, cost_to_record, within_daily_limit
from travelmind.llm import CallRecord, UsageLog

LIMIT = Decimal("0.40")


def allowed(spent: str, unfinished: int) -> bool:
    return within_daily_limit(
        spent=Decimal(spent), unfinished_plans=unfinished, estimate=Decimal("0.11"), limit=LIMIT
    )


def test_unfinished_plans_count_before_their_cost_is_known() -> None:
    assert allowed("0", 2)  # the third plan
    assert not allowed("0", 3)  # a fourth could take the total to 0.44
    assert allowed("0.29", 0)
    assert not allowed("0.2901", 0)


def record(cost: str | None) -> CallRecord:
    return CallRecord(
        purpose="test",
        model="made-up",
        outcome="ok",
        input_tokens=1,
        output_tokens=1,
        cost_usd=Decimal(cost) if cost else None,
        duration_ms=1,
        request_id=None,
    )


def test_a_call_with_an_unknown_price_is_not_counted_as_free() -> None:
    priced = UsageLog([record("0.02")])
    unpriced = UsageLog([record("0.02"), record(None)])

    assert cost_to_record(priced, Decimal("0.11")) == Decimal("0.02")
    assert cost_to_record(unpriced, Decimal("0.11")) == Decimal("0.11")
    assert cost_to_record(UsageLog(), Decimal("0.11")) == 0


def test_requests_are_allowed_again_once_old_ones_have_passed() -> None:
    limiter = RequestLimiter(2, 60)

    assert limiter.allow("a", 0)
    assert limiter.allow("a", 1)
    assert not limiter.allow("a", 59)
    assert limiter.allow("b", 59)  # each client has its own count
    assert limiter.allow("a", 60)
