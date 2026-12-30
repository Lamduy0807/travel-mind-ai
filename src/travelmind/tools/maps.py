"""Places and driving routes from OpenStreetMap data (Nominatim and the OSRM demo server).

Routes ignore traffic, so durations are estimates.
"""

from datetime import timedelta
from typing import Protocol

from pydantic import Field, ValidationError

from travelmind.contracts import Source, SourceType
from travelmind.contracts.base import Contract, ShortText
from travelmind.tools.http import JsonClient, ProviderError

SEARCH_URL = "https://nominatim.openstreetmap.org/search"
ROUTE_URL = "https://router.project-osrm.org/route/v1/driving"
PLACE_AGE = timedelta(days=30)
ROUTE_AGE = timedelta(days=7)


class Place(Contract):
    name: ShortText
    address: str
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    source: Source


class Route(Contract):
    distance_km: float = Field(ge=0, allow_inf_nan=False)
    duration_minutes: int = Field(ge=0)
    source: Source


class MapProvider(Protocol):
    async def find_place(self, query: str, *, country: str | None = "vn") -> Place | None: ...

    async def route(self, start: Place, end: Place) -> Route | None: ...


class OsmMaps:
    def __init__(self, http: JsonClient) -> None:
        self._http = http

    async def find_place(self, query: str, *, country: str | None = "vn") -> Place | None:
        """The best match, or None. A match can be the wrong place: show its address."""
        query = query.strip()
        if not query or len(query) > 200:
            raise ProviderError("a place name needs 1 to 200 characters")
        params = {"q": query, "format": "jsonv2", "limit": "1"}
        if country:
            params["countrycodes"] = country
        data, retrieved = await self._http.get(SEARCH_URL, params, max_age=PLACE_AGE)
        if data == []:
            return None
        try:
            best = data[0]
            return Place(
                name=query,
                address=str(best["display_name"]),
                latitude=float(best["lat"]),
                longitude=float(best["lon"]),
                source=Source(
                    id="osm-place",
                    type=SourceType.PROVIDER,
                    title="© OpenStreetMap contributors (ODbL), search by Nominatim",
                    url=f"https://www.openstreetmap.org/{best['osm_type']}/{int(best['osm_id'])}",
                    retrieved_at=retrieved,
                ),
            )
        except (KeyError, IndexError, TypeError, ValueError, ValidationError) as error:
            raise ProviderError("the place search returned incomplete data") from error

    async def route(self, start: Place, end: Place) -> Route | None:
        """Driving distance and time, or None when there is no road route."""
        path = f"{start.longitude},{start.latitude};{end.longitude},{end.latitude}"
        data, retrieved = await self._http.get(
            f"{ROUTE_URL}/{path}", {"overview": "false"}, max_age=ROUTE_AGE
        )
        try:
            if data["code"] in ("NoRoute", "NoSegment"):
                return None
            if data["code"] != "Ok":
                raise ProviderError(f"routing failed: {str(data['code'])[:50]}")
            best = data["routes"][0]
            metres, seconds = float(best["distance"]), float(best["duration"])
            if metres < 0 or seconds < 0:  # rounding could turn -1 m into -0.0 km
                raise ProviderError("the routing service returned a negative value")
            return Route(
                distance_km=round(metres / 1000, 1),
                duration_minutes=round(seconds / 60),
                source=Source(
                    id="osm-route",
                    type=SourceType.PROVIDER,
                    title="Route by OSRM, © OpenStreetMap contributors (ODbL)",
                    url="https://map.project-osrm.org/",
                    retrieved_at=retrieved,
                ),
            )
        except (KeyError, IndexError, TypeError, ValueError, ValidationError) as error:
            raise ProviderError("the routing service returned incomplete data") from error
