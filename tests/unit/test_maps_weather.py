"""Maps and weather adapters against a fake server. No network is used."""

import asyncio
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest

from travelmind.tools.http import USER_AGENT, JsonClient, ProviderError
from travelmind.tools.maps import OsmMaps, Place
from travelmind.tools.weather import OpenMeteoWeather, WeatherKind, WeatherReport

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)
TODAY = date(2026, 12, 1)
PLACE = [{"display_name": "Somewhere", "lat": "11.9", "lon": "108.4",
          "osm_type": "way", "osm_id": 7}]  # fmt: skip


async def no_sleep(_: float) -> None:
    return None


Reply = httpx2.Response | Exception | Callable[[httpx2.Request], httpx2.Response]


class Server:
    def __init__(self, *replies: Reply) -> None:
        self.replies = list(replies)
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply(request) if callable(reply) else reply


def http(server: Server, cache: Path | None = None, clock: datetime = NOW) -> JsonClient:
    return JsonClient(
        cache_dir=cache,
        transport=httpx2.MockTransport(server),
        clock=lambda: clock,
        sleep=no_sleep,
    )


def ok(data: Any, status: int = 200) -> httpx2.Response:
    return httpx2.Response(status, json=data)


def find(server: Server, **client: Any) -> Place | None:
    return asyncio.run(OsmMaps(http(server, **client)).find_place("Market"))


def test_finds_a_place_and_identifies_the_app() -> None:
    server = Server(ok(PLACE))

    place = find(server)

    assert place is not None
    assert (place.latitude, place.longitude, place.address) == (11.9, 108.4, "Somewhere")
    assert str(place.source.url) == "https://www.openstreetmap.org/way/7"
    assert server.requests[0].headers["user-agent"] == USER_AGENT
    assert server.requests[0].url.params["countrycodes"] == "vn"


def test_unknown_place_is_none() -> None:
    assert find(Server(ok([]))) is None


def test_results_are_cached_with_their_real_retrieval_time(tmp_path: Path) -> None:
    server = Server(ok(PLACE), ok(PLACE))

    find(server, cache=tmp_path)
    later = find(server, cache=tmp_path, clock=NOW + timedelta(days=1))
    assert len(server.requests) == 1
    assert later is not None
    assert later.source.retrieved_at == NOW

    find(server, cache=tmp_path, clock=NOW + timedelta(days=31))
    assert len(server.requests) == 2


@pytest.mark.failure
def test_retries_once_after_a_timeout_or_server_error() -> None:
    assert find(Server(httpx2.ReadTimeout("slow"), ok(PLACE))) is not None
    assert find(Server(ok({}, 503), ok(PLACE))) is not None


@pytest.mark.parametrize(
    ("replies", "expected"),
    [
        ((httpx2.ReadTimeout("x"), httpx2.ReadTimeout("x")), "timed out"),
        ((httpx2.ConnectError("x"), httpx2.ConnectError("x")), "could not be reached"),
        ((ok({}, 500), ok({}, 500)), "HTTP 500"),
        ((ok({}, 429),), "HTTP 429"),
        ((httpx2.Response(200, text="<html>"),), "not JSON"),
        ((ok([{"display_name": "x"}]),), "incomplete"),
        ((ok([PLACE[0] | {"lat": "999"}]),), "incomplete"),
    ],
)
def test_place_failures(replies: tuple[Reply, ...], expected: str) -> None:
    with pytest.raises(ProviderError, match=expected):
        find(Server(*replies))


def route(reply: Reply) -> Any:
    place = find(Server(ok(PLACE)))
    assert place is not None
    return asyncio.run(OsmMaps(http(Server(reply))).route(place, place))


def test_route_is_converted_to_km_and_minutes() -> None:
    result = route(ok({"code": "Ok", "routes": [{"distance": 6540, "duration": 930}]}))

    assert (result.distance_km, result.duration_minutes) == (6.5, 16)


def test_no_road_route_is_none() -> None:
    assert route(ok({"code": "NoRoute"}, 400)) is None


@pytest.mark.parametrize(
    "data",
    [{"code": "Ok", "routes": []}, {"code": "Ok", "routes": [{"distance": -1, "duration": 1}]},
     {"code": "InvalidQuery"}],
)  # fmt: skip
def test_bad_route_data(data: dict[str, Any]) -> None:
    with pytest.raises(ProviderError):
        route(ok(data))


def daily(request: httpx2.Request) -> httpx2.Response:
    """Answers any date range, with warmer and wetter values in even years."""
    first = date.fromisoformat(request.url.params["start_date"])
    last = date.fromisoformat(request.url.params["end_date"])
    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    even = first.year % 2 == 0
    values = {
        "temperature_2m_max": 24 if even else 22,
        "temperature_2m_min": 14,
        "precipitation_sum": 5 if even else 0,
        "precipitation_probability_max": 30,
    }
    data = {name: [values[name]] * len(days) for name in request.url.params["daily"].split(",")}
    return ok({"daily": {"time": [d.isoformat() for d in days]} | data})


def weather(server: Server, start: date, days: int = 4) -> WeatherReport:
    provider = OpenMeteoWeather(http(server))
    return asyncio.run(provider.weather(11.9, 108.4, start=start, days=days, today=TODAY))


def test_near_dates_use_the_forecast() -> None:
    server = Server(daily)

    report = weather(server, date(2026, 12, 13))  # ends on the 16th day

    assert report.kind is WeatherKind.FORECAST
    assert report.days[0].rain_chance == 30
    assert server.requests[0].url.host == "api.open-meteo.com"


def test_far_dates_use_five_past_years_and_say_so() -> None:
    server = Server(*[daily] * 5)

    report = weather(server, date(2027, 1, 15))

    assert report.kind is WeatherKind.TYPICAL
    # January 2026 is complete on 1 December 2026, so it counts.
    assert report.years == (2022, 2023, 2024, 2025, 2026)
    assert (report.days[0].max_c, report.days[0].rain_chance) == (23.2, 60)
    assert {r.url.host for r in server.requests} == {"archive-api.open-meteo.com"}


def test_leap_day_and_dates_not_yet_past() -> None:
    report = weather(Server(*[daily] * 5), date(2028, 2, 29), days=1)

    assert report.years == (2022, 2023, 2024, 2025, 2026)


def test_missing_values_stay_missing() -> None:
    def gaps(request: httpx2.Request) -> httpx2.Response:
        names = request.url.params["daily"].split(",")
        return ok({"daily": {"time": ["2026-12-02"]} | {name: [None] for name in names}})

    report = weather(Server(gaps), date(2026, 12, 2), days=1)

    assert report.days[0].max_c is None
    assert report.days[0].rain_chance is None


@pytest.mark.parametrize("reply", [ok({}), ok({"daily": {"time": []}}), ok({}, 500)])
def test_bad_weather_data(reply: httpx2.Response) -> None:
    with pytest.raises(ProviderError):
        weather(Server(reply, reply), date(2026, 12, 2))


def test_past_dates_are_rejected_without_a_call() -> None:
    server = Server()

    with pytest.raises(ProviderError):
        weather(server, date(2026, 11, 30))

    assert server.requests == []


@pytest.mark.parametrize(
    "address",
    [
        "http://api.open-meteo.com/v1/forecast",  # not encrypted
        "https://127.0.0.1/admin",
        "https://169.254.169.254/latest/meta-data",
        "https://example.com/",
        "https://api.open-meteo.com.example.com/",
        "file:///etc/passwd",
    ],
)
def test_only_the_known_services_are_ever_connected_to(address: str) -> None:
    def refuse(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError("a request was sent")

    client = JsonClient(cache_dir=None, transport=httpx2.MockTransport(refuse))

    with pytest.raises(ProviderError, match="app may connect to"):
        asyncio.run(client.get(address, {}, max_age=timedelta()))


def test_a_redirect_is_not_followed() -> None:
    seen: list[str] = []

    def redirect(request: httpx2.Request) -> httpx2.Response:
        seen.append(request.url.host)
        return httpx2.Response(302, headers={"location": "https://127.0.0.1/admin"})

    client = JsonClient(cache_dir=None, transport=httpx2.MockTransport(redirect))

    with pytest.raises(ProviderError, match="HTTP 302"):
        asyncio.run(client.get("https://api.open-meteo.com/v1/forecast", {}, max_age=timedelta()))
    assert seen == ["api.open-meteo.com"]


@pytest.mark.failure
def test_a_service_that_keeps_failing_is_left_alone_for_a_while() -> None:
    now = NOW
    healthy = False
    asked = 0

    def service(request: httpx2.Request) -> httpx2.Response:
        nonlocal asked
        asked += 1
        return httpx2.Response(200, json=[]) if healthy else httpx2.Response(503)

    client = JsonClient(
        cache_dir=None,
        transport=httpx2.MockTransport(service),
        clock=lambda: now,
        sleep=no_sleep,
    )

    def get() -> Any:
        url = "https://api.open-meteo.com/v1/forecast"
        return asyncio.run(client.get(url, {}, max_age=timedelta()))

    for _ in range(3):
        with pytest.raises(ProviderError, match="HTTP 503"):
            get()
    assert asked == 6  # each get tries twice

    with pytest.raises(ProviderError, match="not being asked"):
        get()
    assert asked == 6  # the service was not contacted

    now += timedelta(seconds=61)
    with pytest.raises(ProviderError, match="HTTP 503"):
        get()  # one look to see whether it is back
    with pytest.raises(ProviderError, match="not being asked"):
        get()

    now += timedelta(seconds=61)
    healthy = True
    assert get()[0] == []
    healthy = False
    with pytest.raises(ProviderError, match="HTTP 503"):
        get()  # the count starts again after a success
