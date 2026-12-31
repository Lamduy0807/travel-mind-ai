"""Signing in, and keeping one user's data from another. No live calls."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import create_async_engine

from tests.integration.test_api import TestSettings
from tests.integration.test_database import alembic_config
from travelmind.api.app import create_app
from travelmind.api.dependencies import SESSION_COOKIE, get_now, get_today
from travelmind.api.plans import get_queue
from travelmind.auth import hash_password
from travelmind.config import LOCAL_USER
from travelmind.db.users import UserStore
from travelmind.runtime import run

PASSWORD = "a long made-up password"  # noqa: S105  (made up, for tests)
NOW = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
TRIP = {
    "origin": "Example City",
    "destination": "Example Town",
    "start_date": "2027-01-15",
    "duration_days": 3,
    "guest_count": 2,
}


class Queue:
    async def send(self, run_id: str) -> None:
        pass


class Site:
    def __init__(self, url: URL) -> None:
        self.url = url
        self.now = NOW
        self.user_id = LOCAL_USER
        settings = TestSettings(test_database_url=url.render_as_string(hide_password=False))
        self.app = create_app(settings)
        self.app.dependency_overrides[get_now] = lambda: self.now
        self.app.dependency_overrides[get_today] = lambda: NOW.date()
        self.app.dependency_overrides[get_queue] = Queue

    def account(self, email: str) -> uuid.UUID:
        async def main() -> uuid.UUID:
            engine = create_async_engine(self.url)
            try:
                return await UserStore(engine).create(email, hash_password(PASSWORD))
            finally:
                await engine.dispose()

        return run(main())

    def browser(self, http: TestClient, email: str) -> TestClient:
        """A second browser on the same running app, signed in."""
        other = TestClient(self.app, base_url="http://localhost")
        other.portal = http.portal  # one event loop, which the database connections belong to
        assert login(other, email).status_code == 200
        return other


def login(http: TestClient, email: str, password: str = PASSWORD) -> Any:
    return http.post("/api/v1/auth/login", json={"email": email, "password": password})


@pytest.fixture
def site(empty_database: URL) -> Iterator[tuple[Site, TestClient]]:
    command.upgrade(alembic_config(empty_database), "head")
    site = Site(empty_database)
    site.account("an@example.com")
    with TestClient(site.app, base_url="http://localhost") as http:
        yield site, http


def test_every_endpoint_but_signing_in_needs_a_user(site: tuple[Site, TestClient]) -> None:
    app, http = site[0].app, site[1]
    open_paths = {"/api/v1/auth/login", "/api/v1/auth/logout"}
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        if path in open_paths:
            continue
        url = path.replace("{trip_id}", str(uuid.uuid4())).replace("{run_id}", str(uuid.uuid4()))
        for method in methods:
            reply = http.request(method.upper(), url, json={} if method == "post" else None)
            assert reply.status_code == 401, f"{method} {path}: {reply.status_code}"
            checked += 1
    assert checked >= 12


def test_signing_in_and_out(site: tuple[Site, TestClient]) -> None:
    http = site[1]

    reply = login(http, "  AN@Example.com ")

    assert reply.json() == {"email": "an@example.com"}
    cookie = reply.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert http.get("/api/v1/auth/me").status_code == 200
    token = http.cookies[SESSION_COOKIE]

    assert http.post("/api/v1/auth/logout").status_code == 204
    assert http.get("/api/v1/auth/me").status_code == 401
    http.cookies.set(SESSION_COOKIE, token)  # a copy of the old cookie no longer works
    assert http.get("/api/v1/auth/me").status_code == 401


def test_a_wrong_password_and_an_unknown_email_look_the_same(
    site: tuple[Site, TestClient],
) -> None:
    http = site[1]

    wrong = login(http, "an@example.com", "not the password at all")
    unknown = login(http, "nobody@example.com")

    assert (wrong.status_code, wrong.json()) == (unknown.status_code, unknown.json())
    assert wrong.status_code == 401
    assert "set-cookie" not in wrong.headers


def test_guessing_is_stopped_for_a_while(site: tuple[Site, TestClient]) -> None:
    here, http = site
    for _ in range(5):
        login(http, "an@example.com", "wrong guess here")

    assert login(http, "an@example.com").status_code == 429  # even the right one must wait

    here.now += timedelta(minutes=16)
    assert login(http, "an@example.com").status_code == 200


def test_a_session_ends_after_two_weeks(site: tuple[Site, TestClient]) -> None:
    here, http = site
    login(http, "an@example.com")

    here.now += timedelta(days=14)

    assert http.get("/api/v1/auth/me").status_code == 401


def test_one_user_cannot_open_anothers_trip_or_plan(site: tuple[Site, TestClient]) -> None:
    here, http = site
    here.account("binh@example.com")
    an = here.browser(http, "an@example.com")
    binh = here.browser(http, "binh@example.com")
    trip = an.post("/api/v1/trips", json={"requirements": TRIP}).json()["trip"]["id"]
    plan = an.post("/api/v1/plans", json={"requirements": TRIP}).json()["run_id"]

    for path in (f"/api/v1/trips/{trip}", f"/api/v1/trips/{trip}/sources"):
        assert (an.get(path).status_code, binh.get(path).status_code) == (200, 404), path
    for path in (f"/api/v1/plans/{plan}", f"/api/v1/plans/{plan}/versions"):
        assert (an.get(path).status_code, binh.get(path).status_code) == (200, 404), path
    assert binh.get(f"/api/v1/plans/{plan}/events").status_code == 404
    decision = {"action": "approve"}
    assert binh.post(f"/api/v1/plans/{plan}/decision", json=decision).status_code == 404
    assert binh.post(f"/api/v1/plans/{plan}/retry").status_code == 404


def test_the_first_account_keeps_what_was_made_before(empty_database: URL) -> None:
    command.upgrade(alembic_config(empty_database), "head")
    here = Site(empty_database)

    assert here.account("first@example.com") == LOCAL_USER
    assert here.account("second@example.com") != LOCAL_USER


def test_another_website_cannot_act_for_a_signed_in_user(site: tuple[Site, TestClient]) -> None:
    http = site[1]
    login(http, "an@example.com")

    for source in ("cross-site", "same-site"):
        reply = http.post("/api/v1/auth/logout", headers={"Sec-Fetch-Site": source})
        assert reply.status_code == 403
    assert http.get("/api/v1/auth/me").status_code == 200


def test_the_list_shows_only_your_own_plans(site: tuple[Site, TestClient]) -> None:
    here, http = site
    here.account("binh@example.com")
    an = here.browser(http, "an@example.com")
    binh = here.browser(http, "binh@example.com")
    first = an.post("/api/v1/plans", json={"requirements": TRIP}).json()["run_id"]
    second = an.post("/api/v1/plans", json={"text": "a private wish"}).json()["run_id"]

    listed = an.get("/api/v1/plans").json()

    assert [one["run_id"] for one in listed] == [second, first]  # newest first
    assert listed[0]["destination"] is None  # nothing has read the request yet
    assert "private wish" not in an.get("/api/v1/plans").text
    assert binh.get("/api/v1/plans").json() == []
