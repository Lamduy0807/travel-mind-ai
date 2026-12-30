"""Reads places and VND amounts from page text. Code only, so a model never does the sums."""

import re
import unicodedata
from decimal import Decimal

from travelmind.agents.evidence import normalise

# Other names people use for the same place, after folding.
ALIASES = (
    ("tp hcm", "tphcm", "hcm", "ho chi minh", "sai gon", "saigon", "sgn"),
    ("ha noi", "hanoi"),
    ("da lat", "dalat"),
    ("da nang", "danang"),
    ("nha trang", "nhatrang"),
    ("vung tau", "vungtau"),
)

_NUMBER = r"\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d{1,2})?"
_UNITS = {
    "đ": 1,
    "₫": 1,
    "vnđ": 1,
    "vnd": 1,
    "đồng": 1,
    "dong": 1,
    "k": 1_000,
    "nghìn": 1_000,
    "ngàn": 1_000,
    "triệu": 1_000_000,
    "tr": 1_000_000,
}
_PRICE = re.compile(
    rf"(?<![\d.,])(?:(?P<low>{_NUMBER})\s*(?:-|–|~|đến|to)\s*)?(?P<high>{_NUMBER})\s*"  # noqa: RUF001 - pages write ranges with an en dash
    rf"(?P<unit>{'|'.join(sorted(_UNITS, key=len, reverse=True))})(?!\w)"
)


def fold(text: str) -> str:
    """Lower case without accents or punctuation, so "Đà-Lạt" matches "da lat"."""
    plain = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", plain).split())


def _pattern(place: str) -> str:
    name = fold(place)
    names = next((group for group in ALIASES if name in group), (name,))
    return rf"\b(?:{'|'.join(re.escape(n) for n in names)})\b"


def mentions(text: str, place: str) -> bool:
    """Whether folded text names the place."""
    return bool(fold(place)) and bool(re.search(_pattern(place), text))


def without_place(text: str, place: str) -> str:
    """Folded text with the place name taken out."""
    return " ".join(re.sub(_pattern(place), " ", text).split()) if fold(place) else text


def _amount(number: str, unit: str) -> int:
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", number):
        value = Decimal(re.sub(r"[.,]", "", number))
    else:
        value = Decimal(number.replace(",", "."))
    return int(value * _UNITS[unit])


def read_prices(passage: str, *, minimum: int, maximum: int) -> tuple[int, int] | None:
    """The lowest and highest VND amount in the passage within the bounds, or None."""
    found: list[int] = []
    for match in _PRICE.finditer(normalise(passage)):
        for number in (match["low"], match["high"]):
            if number is not None:
                found.append(_amount(number, match["unit"]))
    usable = [value for value in found if minimum <= value <= maximum]
    return (min(usable), max(usable)) if usable else None
