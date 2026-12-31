import uuid
from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
from alembic import command
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import URL

from tests.integration.test_database import alembic_config
from tests.unit.test_extraction import draft
from tests.unit.test_research_agent import FakeSearch, found, pick
from travelmind.api.app import Services, create_app, get_services
from travelmind.api.dependencies import get_today, get_user_id
from travelmind.config import LOCAL_USER, Settings
from travelmind.llm import FakeLLMClient, LLMError, UsageLog
from travelmind.tools import SearchError

TRIPS = "/api/v1/trips"
REQUIREMENTS = {
    "origin": "Ho Chi Minh City",
    "destination": "Da Lat",
    "start_date": "2027-01-15",
    "duration_days": 4,
    "guest_count": 5,
    "budget_per_person": {"maximum": "3500000", "currency": "VND"},
}


class TestSettings(Settings):
    __test__ = False
    test_database_url: str

    def database_url(self) -> URL:
        from sqlalchemy import make_url

        return make_url(self.test_database_url)


class Api:
    def __init__(self, app: FastAPI, http: TestClient) -> None:
        self.app = app
        self.http = http

    def paid_services(self, llm: FakeLLMClient, search: FakeSearch | None = None) -> None:
        services = Services(llm=llm, search=search or FakeSearch(), usage=UsageLog())
        self.app.dependency_overrides[get_services] = lambda: services

    def create(self, body: dict[str, Any] | None = None) -> str:
        reply = self.http.post(TRIPS, json=body or {"requirements": REQUIREMENTS})
        assert reply.status_code == 201, reply.text
        return str(reply.json()["trip"]["id"])


@pytest.fixture
def api(empty_database: URL) -> Iterator[Api]:
    command.upgrade(alembic_config(empty_database), "head")
    settings = TestSettings(test_database_url=empty_database.render_as_string(hide_password=False))
    app = create_app(settings)
    app.dependency_overrides[get_today] = lambda: date(2026, 12, 1)
    app.dependency_overrides[get_user_id] = lambda: LOCAL_USER  # signing in: test_auth.py
    with TestClient(app, base_url="http://localhost") as http:
        api = Api(app, http)
        api.paid_services(FakeLLMClient())  # no test may reach a real provider
        yield api


def test_create_and_read_a_trip(api: Api) -> None:
    trip_id = api.create()

    trip = api.http.get(f"{TRIPS}/{trip_id}").json()

    assert trip["status"] == "draft"
    assert trip["requirements"]["destination"] == "Da Lat"
    assert trip["requirements"]["budget_per_person"]["maximum"] == "3500000"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"text": "go", "requirements": REQUIREMENTS},
        {"requirements": REQUIREMENTS | {"guest_count": 0}},
        {"requirements": REQUIREMENTS | {"start_date": "2020-01-01"}},
        {"text": "x" * 2001},
    ],
)
def test_rejects_bad_requests(api: Api, body: dict[str, Any]) -> None:
    assert api.http.post(TRIPS, json=body).status_code == 422


def test_text_asks_for_missing_details_then_creates_the_trip(api: Api) -> None:
    llm = FakeLLMClient([draft(guest_count=None).model_dump(), draft(guest_count=6).model_dump()])
    api.paid_services(llm)

    first = api.http.post(TRIPS, json={"text": "Đi Đà Lạt"}).json()
    assert first["status"] == "needs_input"
    assert first["question"] == "Có bao nhiêu người đi?"

    trip_id = api.create({"text": "6 người", "previous": first["previous"]})

    trip = api.http.get(f"{TRIPS}/{trip_id}").json()
    assert trip["requirements"]["guest_count"] == 6


def test_model_failure_is_a_clear_error(api: Api) -> None:
    api.paid_services(FakeLLMClient([LLMError("Claude API timed out")]))

    reply = api.http.post(TRIPS, json={"text": "Đi Đà Lạt"})

    assert (reply.status_code, reply.json()["detail"]) == (502, "Claude API timed out")


def test_research_saves_facts_sources_and_the_run(api: Api) -> None:
    trip_id = api.create()
    api.paid_services(
        FakeLLMClient([{"selections": [pick()]}]),
        FakeSearch(found("https://example.com/a"), found("https://example.com/b")),
    )

    run = api.http.post(f"{TRIPS}/{trip_id}/research").json()

    assert run["status"] == "success", run
    assert run["facts"][0]["value"] == "free to visit"
    sources = api.http.get(f"{TRIPS}/{trip_id}/sources").json()
    assert [s["key"] for s in sources] == run["facts"][0]["source_ids"]
    assert sources[0]["url"] == "https://example.com/a"
    assert api.http.get(f"/api/v1/agents/runs/{run['id']}").json() == run
    assert api.http.get(f"{TRIPS}/{trip_id}").json()["status"] == "researched"


def test_failed_research_is_recorded(api: Api) -> None:
    trip_id = api.create()
    api.paid_services(FakeLLMClient(), FakeSearch(SearchError("down"), SearchError("down")))

    run = api.http.post(f"{TRIPS}/{trip_id}/research").json()

    assert run["status"] == "failed"
    assert "search failed: down" in run["warnings"]
    assert api.http.get(f"{TRIPS}/{trip_id}").json()["status"] == "draft"


def test_another_user_cannot_see_the_trip(api: Api) -> None:
    trip_id = api.create()
    api.app.dependency_overrides[get_user_id] = lambda: uuid.uuid4()

    assert api.http.get(f"{TRIPS}/{trip_id}").status_code == 404
    assert api.http.get(f"{TRIPS}/{trip_id}/sources").status_code == 404
    assert api.http.post(f"{TRIPS}/{trip_id}/research").status_code == 404


def test_unknown_host_name_is_refused(api: Api) -> None:
    reply = api.http.get(f"{TRIPS}/{uuid.uuid4()}", headers={"host": "evil.example"})

    assert reply.status_code == 400
