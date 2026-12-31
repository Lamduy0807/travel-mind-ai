"""Polite JSON GET for free public services: timeout, one retry, rate limit and a file cache."""

import asyncio
import hashlib
import json
import time
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2

# Identifies the app, as the OpenStreetMap usage policy requires. No personal details.
USER_AGENT = "TravelMindAI-learning/0.1"
TIMEOUT_SECONDS = 15
ATTEMPTS = 2
MIN_SECONDS_BETWEEN_REQUESTS = 1.1  # per host; the public map servers allow one per second
# The only places this app ever connects to by address. Links found in search results are shown to
# the organizer but never fetched.
ALLOWED_HOSTS = frozenset(
    {
        "nominatim.openstreetmap.org",
        "router.project-osrm.org",
        "api.open-meteo.com",
        "archive-api.open-meteo.com",
        "commons.wikimedia.org",
    }
)
MAX_REPLY_BYTES = 5 * 1024 * 1024
# After this many failed requests in a row a service is not asked for a while (a circuit breaker).
FAILURES_TO_OPEN = 3
OPEN_FOR = timedelta(seconds=60)


class ProviderError(Exception):
    """An external service failed or returned something unusable."""


class JsonClient:
    def __init__(
        self,
        *,
        cache_dir: Path | None,
        transport: httpx2.AsyncBaseTransport | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._cache_dir = cache_dir
        self._transport = transport
        self.clock = clock
        self._sleep = sleep
        self._last_request: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._failures: dict[str, int] = {}  # failed requests in a row, per host
        self._left_alone_until: dict[str, datetime] = {}

    async def get(
        self, url: str, params: Mapping[str, str], *, max_age: timedelta
    ) -> tuple[Any, datetime]:
        """Returns the data and when it was really retrieved, which may be in the past."""
        key = hashlib.sha256(json.dumps([url, sorted(params.items())]).encode()).hexdigest()
        path = self._cache_dir / f"{key}.json" if self._cache_dir else None
        cached = self._read(path, max_age)
        if cached is not None:
            return cached
        data = await self._fetch(url, params)
        # Some services report an error in a successful reply. Caching it would keep it for days.
        if isinstance(data, dict) and "error" in data:
            raise ProviderError(f"{httpx2.URL(url).host} answered with an error")
        now = self.clock()
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps({"retrieved_at": now.isoformat(), "data": data}), encoding="utf-8"
            )
        return data, now

    def _read(self, path: Path | None, max_age: timedelta) -> tuple[Any, datetime] | None:
        if path is None or not path.exists():
            return None
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
            retrieved = datetime.fromisoformat(entry["retrieved_at"])
            return (entry["data"], retrieved) if self.clock() - retrieved <= max_age else None
        except (ValueError, KeyError, TypeError):
            return None  # a damaged cache file is simply fetched again

    async def _fetch(self, url: str, params: Mapping[str, str]) -> Any:
        address = httpx2.URL(url)
        host = address.host
        if address.scheme != "https" or host not in ALLOWED_HOSTS:
            raise ProviderError(f"{host} is not a service this app may connect to")
        until = self._left_alone_until.get(host)
        if until is not None and self.clock() < until:
            raise ProviderError(f"{host} keeps failing and is not being asked for now")
        problem = ""
        async with httpx2.AsyncClient(
            transport=self._transport,
            timeout=TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=False,  # a redirect could lead anywhere
        ) as client:
            for _ in range(ATTEMPTS):
                await self._wait_for_turn(host)
                try:
                    response = await client.get(url, params=dict(params))
                except httpx2.TimeoutException:
                    problem = "timed out"
                    continue
                except httpx2.HTTPError:
                    problem = "could not be reached"
                    continue
                if response.status_code >= 500:
                    problem = f"returned HTTP {response.status_code}"
                    continue
                # A 4xx will not improve by asking again. OSRM uses 400 for "no route".
                if response.status_code == 429:  # asking again at once would be rude
                    self._failed(host)
                if response.status_code not in (200, 400):
                    raise ProviderError(f"{host} returned HTTP {response.status_code}")
                if len(response.content) > MAX_REPLY_BYTES:
                    raise ProviderError(f"{host} returned too much")
                self._failures.pop(host, None)  # it is answering
                self._left_alone_until.pop(host, None)
                try:
                    return response.json()
                except ValueError:
                    raise ProviderError(f"{host} returned something that is not JSON") from None
        self._failed(host)
        raise ProviderError(f"{host} {problem}")

    def _failed(self, host: str) -> None:
        self._failures[host] = self._failures.get(host, 0) + 1
        # The count is kept, so after the pause a single further failure starts the next one.
        if self._failures[host] >= FAILURES_TO_OPEN:
            self._left_alone_until[host] = self.clock() + OPEN_FOR

    async def _wait_for_turn(self, host: str) -> None:
        async with self._locks.setdefault(host, asyncio.Lock()):
            last = self._last_request.get(host)
            if last is not None:
                wait = MIN_SECONDS_BETWEEN_REQUESTS - (time.monotonic() - last)
                if wait > 0:
                    await self._sleep(wait)
            self._last_request[host] = time.monotonic()
