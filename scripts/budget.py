"""Calculate a budget from a file of your own costs. Free: no model is involved.

uv run python scripts/budget.py examples/budget.json
"""

import sys
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from travelmind.budget import Basis, Category, CostItem, calculate_budget
from travelmind.contracts import Money, TripRequirements


class Cost(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Category
    label: str
    basis: Basis
    amount: int | None = None  # leave out when you do not know it
    times: int = 1


class BudgetFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = ""
    trip: TripRequirements
    currency: str = "VND"
    costs: list[Cost]


def to_item(cost: Cost, currency: str) -> CostItem:
    if cost.amount is None:
        return CostItem.model_validate(
            cost.model_dump(exclude={"amount"}) | {"amount": None, "status": "missing"}
        )
    money = Money(amount=cost.amount, currency=currency)
    return CostItem.from_user(cost.category, cost.label, cost.basis, money, times=cost.times)


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: uv run python scripts/budget.py examples/budget.json")
        return 2
    try:
        data = BudgetFile.model_validate_json(Path(sys.argv[1]).read_text(encoding="utf-8"))
        report = calculate_budget(
            data.trip, [to_item(c, data.currency) for c in data.costs], currency=data.currency
        )
    except (OSError, ValidationError) as error:
        print(f"Failed: {error}")
        return 1

    for line in report.lines:
        total = "missing" if line.group_total is None else f"{line.group_total:,.0f}"
        print(f"{line.item.category:<14} {line.item.label:<34} {total:>14}  ({line.item.status})")
    at_least = "" if report.is_complete else "at least "
    print(f"\nGroup total: {at_least}{report.known_total:,.0f} {report.currency}")
    print(f"Per person:  {at_least}{report.known_per_person:,.0f} {report.currency}")
    if report.missing:
        print(f"Missing:     {', '.join(report.missing)}")
    print(f"Verdict:     {report.verdict}")
    if report.over_by_per_person is not None:
        print(f"Over by:     {report.over_by_per_person:,.0f} {report.currency} per person")
    for warning in report.warnings:
        print(f"Warning: {warning}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(main())
