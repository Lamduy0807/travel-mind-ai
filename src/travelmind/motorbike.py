"""Whether a trip is ridden on motorbikes, and what that costs. Code only, never a model.

The number of motorbikes and the fuel they use are planning assumptions, shown with the cost. The
prices come from the organizer and the distance from the map service.
"""

import math
import re
from decimal import ROUND_CEILING, Decimal

from travelmind.agents.text import fold
from travelmind.budget import USER_SOURCE_ID, Basis, Category, CostItem
from travelmind.contracts import FactStatus, Money, TripRequirements
from travelmind.contracts.money import CURRENCIES_WITHOUT_MINOR_UNIT
from travelmind.tools.maps import Route

PEOPLE_PER_MOTORBIKE = 2
LITRES_PER_100_KM = Decimal("2.5")

_RIDES = re.compile(r"\b(xe may|motorbikes?|motorcycles?|scooters?)\b")
_NOT = re.compile(r"\b(khong|not|no)( (di|dung|bang|by|a))? (xe may|motorbike|motorcycle|scooter)")
_RENT = re.compile(r"\b(thue|rent|rented|hire|hired)\b")


def by_motorbike(trip: TripRequirements) -> bool:
    wish = fold(trip.transport_preference or "")
    return bool(_RIDES.search(wish)) and not _NOT.search(wish)


def _rented(trip: TripRequirements) -> bool:
    if trip.motorbike and trip.motorbike.rented is not None:
        return trip.motorbike.rented
    return bool(_RENT.search(fold(trip.transport_preference or "")))


def _cost(
    label: str, basis: Basis, amount: Money | None, status: FactStatus, sources: tuple[str, ...]
) -> CostItem:
    return CostItem(
        category=Category.TRANSPORT,
        label=label,
        basis=basis,
        amount=amount,
        status=status if amount else FactStatus.MISSING,
        source_ids=sources if amount else (),
    )


def motorbike_costs(trip: TripRequirements, road: Route | None) -> list[CostItem]:
    """Fuel there and back, and the rent when the motorbikes are not the travellers' own."""
    bikes = math.ceil(trip.guest_count / PEOPLE_PER_MOTORBIKE)
    known = trip.motorbike
    # No commas in a label: the page splits the list of missing costs on them.
    label = f"fuel for {bikes} motorbike(s): distance not known"
    fuel = None
    sources: tuple[str, ...] = ()
    if road is not None:
        distance = Decimal(str(road.distance_km)) * 2
        label = (
            f"fuel for {bikes} motorbike(s): about {round(distance)} km there and back "
            f"at {LITRES_PER_100_KM} L/100 km"
        )
        price = known.fuel_price_per_litre if known else None
        if price is not None:
            litres = distance * LITRES_PER_100_KM / 100
            unit = "1" if price.currency in CURRENCIES_WITHOUT_MINOR_UNIT else "0.01"
            total = (price.amount * litres * bikes).quantize(Decimal(unit), rounding=ROUND_CEILING)
            fuel = Money(amount=total, currency=price.currency)
            sources = (USER_SOURCE_ID, road.source.id)
    items = [_cost(label, Basis.GROUP, fuel, FactStatus.ESTIMATED, sources)]

    if _rented(trip):
        daily = known.rental_price_per_day if known else None
        rent = Money(amount=daily.amount * bikes, currency=daily.currency) if daily else None
        items.append(
            _cost(
                f"rent of {bikes} motorbike(s)",
                Basis.GROUP_PER_DAY,
                rent,
                FactStatus.USER_PROVIDED,
                (USER_SOURCE_ID,),
            )
        )
    return items
