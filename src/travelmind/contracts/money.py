"""Money amounts."""

from decimal import Decimal
from typing import Annotated, Self

from pydantic import Field, StringConstraints, model_validator

from travelmind.contracts.base import Contract

CurrencyCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
Amount = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]

CURRENCIES_WITHOUT_MINOR_UNIT = frozenset({"VND", "JPY", "KRW"})


def check_minor_units(amount: Decimal, currency: str) -> None:
    if currency in CURRENCIES_WITHOUT_MINOR_UNIT and amount != amount.to_integral_value():
        raise ValueError(f"{currency} amounts must be whole numbers")


class Money(Contract):
    amount: Amount
    currency: CurrencyCode

    @model_validator(mode="after")
    def _whole_amount(self) -> Self:
        check_minor_units(self.amount, self.currency)
        return self
