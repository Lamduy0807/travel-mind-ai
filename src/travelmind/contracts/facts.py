"""External facts and where they came from."""

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Self

from pydantic import AwareDatetime, HttpUrl, field_validator, model_validator

from travelmind.contracts.base import Contract, LongText, ShortText
from travelmind.contracts.money import Money


class SourceType(StrEnum):
    OFFICIAL = "official"
    PROVIDER = "provider"
    THIRD_PARTY = "third_party"
    USER = "user"


class Source(Contract):
    id: ShortText
    type: SourceType
    title: ShortText
    url: HttpUrl | None = None
    retrieved_at: AwareDatetime
    published_on: date | None = None
    expires_at: AwareDatetime | None = None

    @field_validator("retrieved_at", "expires_at")
    @classmethod
    def _to_utc(cls, value: datetime | None) -> datetime | None:
        return value.astimezone(UTC) if value else None

    @model_validator(mode="after")
    def _url_required(self) -> Self:
        if self.url is None and self.type is not SourceType.USER:
            raise ValueError("a URL is required unless the user provided the information")
        return self


class FactStatus(StrEnum):
    VERIFIED = "verified"
    ESTIMATED = "estimated"
    USER_PROVIDED = "user_provided"
    MISSING = "missing"


class Fact(Contract):
    """One claim, such as subject "Homestay A", attribute "price per night"."""

    subject: ShortText
    attribute: ShortText
    value: Money | LongText | None
    status: FactStatus
    source_ids: tuple[ShortText, ...] = ()

    @model_validator(mode="after")
    def _status_matches_evidence(self) -> Self:
        if self.status is FactStatus.MISSING:
            if self.value is not None:
                raise ValueError("a missing fact must not have a value")
        elif self.value is None:
            raise ValueError(f"a {self.status} fact needs a value")
        elif not self.source_ids:
            raise ValueError(f"a {self.status} fact needs a source")
        return self
