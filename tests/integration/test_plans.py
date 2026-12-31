"""Background planning: API, job execution, progress and recovery. No live calls."""

import asyncio
import json
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Any

import pytest
from alembic import command
from fastapi import FastAPI
from fastapi.testclient import TestClient
from redis.asyncio import Redis
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import create_async_engine

from tests.integration.conftest import execute
from tests.integration.test_api import TestSettings
from tests.integration.test_database import alembic_config
from tests.integration.test_workflow import RoutedLLM
from travelmind.api.app import create_app
from travelmind.api.dependencies import get_today, get_user_id
from travelmind.api.plans import get_photos, get_queue
from travelmind.config import LOCAL_USER
from travelmind.db.itineraries import ItineraryStore
from travelmind.db.jobs import Job, JobStatus, JobStore
from travelmind.extraction import TripDraft
from travelmind.fakes import demo_maps, demo_search
from travelmind.jobs.execute import Run, execute_job
from travelmind.jobs.queue import TaskiqQueue, create_broker
from travelmind.jobs.worker import serve
from travelmind.llm import LLMError
from travelmind.orchestration import TripWorkflow, open_checkpointer
from travelmind.runtime import run
from travelmind.tools.photos import Candidate

PLANS = "/api/v1/plans"
TODAY = date(2026, 12, 1)
TRIP = {
    "origin": "Example City",
    "destination": "Example Town",
    "start_date": "2027-01-15",
    "duration_days": 3,
    "guest_count": 2,
}


class Queue:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send(self, run_id: str) -> None:
        self.sent.append(run_id)


class Harness:
    def __init__(self, http: TestClient, url: URL, queue: Queue, app: FastAPI) -> None:
        self.app = app
        self.http = http
        self.url = url
        self.queue = queue

    def start(self, body: dict[str, Any] | None = None) -> str:
        reply = self.http.post(PLANS, json=body or {"requirements": TRIP})
        assert reply.status_code == 202, reply.text
        assert reply.json()["status"] == "queued"
        return str(reply.json()["run_id"])

    def work(self, run_id: str, llm: RoutedLLM | None = None) -> RoutedLLM:
        """Do what the worker does for one message."""
        model = llm or RoutedLLM()

        async def main() -> None:
            engine = create_async_engine(self.url)
            store = ItineraryStore(self.url)
            async with open_checkpointer(self.url) as saver:

                def make_run(job: Job) -> Run:
                    return Run(
                        TripWorkflow(
                            model,
                            demo_search(),
                            demo_maps(),
                            saver,
                            store=store,
                            user_id=job.user_id,
                        )
                    )

                await execute_job(run_id, jobs=JobStore(engine), make_run=make_run, today=TODAY)
            await store.close()
            await engine.dispose()

        run(main())
        return model

    def get(self, run_id: str) -> dict[str, Any]:
        reply = self.http.get(f"{PLANS}/{run_id}")
        assert reply.status_code == 200, reply.text
        return dict(reply.json())

    def events(self, run_id: str, after: int = 0) -> list[dict[str, Any]]:
        reply = self.http.get(f"{PLANS}/{run_id}/events", headers={"Last-Event-ID": str(after)})
        assert reply.headers["content-type"].startswith("text/event-stream")
        found = []
        for block in reply.text.split("\n\n"):
            lines = dict(
                line.split(": ", 1) for line in block.splitlines() if not line.startswith(":")
            )
            if lines:
                found.append(
                    json.loads(lines["data"]) | {k: lines[k] for k in ("event", "id") if k in lines}
                )
        return found


@pytest.fixture
def plans(empty_database: URL) -> Iterator[Harness]:
    command.upgrade(alembic_config(empty_database), "head")
    settings = TestSettings(test_database_url=empty_database.render_as_string(hide_password=False))
    app = create_app(settings)
    queue = Queue()
    app.dependency_overrides[get_today] = lambda: TODAY
    app.dependency_overrides[get_user_id] = lambda: LOCAL_USER  # signing in: test_auth.py
    app.dependency_overrides[get_queue] = lambda: queue
    with TestClient(app, base_url="http://localhost") as http:
        yield Harness(http, empty_database, queue, app)


def test_starting_returns_at_once_and_the_worker_does_the_work(plans: Harness) -> None:
    run_id = plans.start()
    assert plans.queue.sent == [run_id]
    assert plans.get(run_id)["plan"] is None  # nothing has run yet

    plans.work(run_id)

    shown = plans.get(run_id)
    assert shown["status"] == "waiting_approval"
    assert shown["plan"]["version"] == 1
    assert shown["plan"]["itinerary"]["data"]["days"]
    # The page shows every fact with its source, so each result comes with its own list.
    for name in ("research", "transport", "accommodation", "activities"):
        assert shown["plan"][name]["sources"], name


def test_each_step_can_be_watched_and_resumed_from_an_event(plans: Harness) -> None:
    run_id = plans.start()
    plans.work(run_id)

    events = plans.events(run_id)

    steps = [(e["step"], e["status"]) for e in events if e["event"] == "step"]
    for name in ("research", "transport", "accommodation", "activities", "itinerary", "review"):
        assert steps.index((name, "started")) < steps.index((name, "finished"))
    assert steps[-1] == ("approval", "waiting")
    assert events[-1] == {"event": "status", "status": "waiting_approval", "error": None}
    later = plans.events(run_id, after=int(events[-3]["id"]))
    assert [e["event"] for e in later] == ["step", "status"]


def test_approving_through_the_api(plans: Harness) -> None:
    run_id = plans.start()
    plans.work(run_id)

    reply = plans.http.post(f"{PLANS}/{run_id}/decision", json={"action": "approve"})
    assert (reply.status_code, reply.json()["status"]) == (202, "queued")
    again = plans.http.post(f"{PLANS}/{run_id}/decision", json={"action": "reject"})
    assert again.status_code == 409  # the first decision is already on its way
    plans.work(run_id)

    assert plans.get(run_id)["status"] == "done"
    [version] = plans.http.get(f"{PLANS}/{run_id}/versions").json()
    assert version["status"] == "approved"


def test_a_question_is_answered(plans: Harness) -> None:
    incomplete = dict.fromkeys(TripDraft.model_fields) | {
        "language": "vi",
        "origin": "Example City",
        "destination": "Example Town",
        "start_day": 15,
        "start_month": 1,
        "duration_days": 3,
    }
    run_id = plans.start({"text": "Đi Example Town"})

    plans.work(run_id, RoutedLLM(incomplete))
    asked = plans.get(run_id)
    assert (asked["status"], bool(asked["plan"]["question"])) == ("waiting_answer", True)
    assert "text" not in asked["plan"]

    plans.http.post(f"{PLANS}/{run_id}/answer", json={"answer": "2 người"})
    plans.work(run_id, RoutedLLM(incomplete | {"guest_count": 2}))

    assert plans.get(run_id)["status"] == "waiting_approval"


def test_a_second_delivery_does_nothing(plans: Harness) -> None:
    run_id = plans.start()
    plans.work(run_id)

    model = plans.work(run_id)

    assert model.requests == []


@pytest.mark.failure
def test_a_failed_plan_can_be_retried(plans: Harness) -> None:
    run_id = plans.start({"text": "Đi Example Town"})
    plans.work(run_id, RoutedLLM(LLMError("the model is unavailable")))
    failed = plans.get(run_id)
    assert (failed["status"], failed["error"]) == ("failed", "the model is unavailable")

    assert plans.http.post(f"{PLANS}/{run_id}/retry").status_code == 202
    draft = dict.fromkeys(TripDraft.model_fields) | {
        "language": "vi",
        "origin": "Example City",
        "destination": "Example Town",
        "start_day": 15,
        "start_month": 1,
        "duration_days": 3,
        "guest_count": 2,
    }
    plans.work(run_id, RoutedLLM(draft))

    assert plans.get(run_id)["status"] == "waiting_approval"
    stored = f"SELECT command IS NULL FROM plan_jobs WHERE run_id = '{run_id}'"  # noqa: S608
    assert asyncio.run(execute(plans.url, stored)) is True  # the request text is gone


@pytest.mark.failure
def test_a_job_whose_worker_died_is_picked_up_again(plans: Harness) -> None:
    run_id = plans.start()

    async def claim_and_vanish() -> tuple[list[str], list[str]]:
        engine = create_async_engine(plans.url)
        jobs = JobStore(engine)
        assert await jobs.claim(run_id) is not None
        assert await jobs.claim(run_id) is None  # it is being worked on
        before = await jobs.take_stale()
        await execute(plans.url, "UPDATE plan_jobs SET updated_at = now() - interval '1 hour'")
        after = await jobs.take_stale()
        await engine.dispose()
        return before, after

    before, after = asyncio.run(claim_and_vanish())
    assert (before, after) == ([], [run_id])
    plans.work(run_id)

    assert plans.get(run_id)["status"] == "waiting_approval"


def test_only_a_few_plans_at_once_and_only_your_own(plans: Harness) -> None:
    ids = [plans.start() for _ in range(3)]
    assert plans.http.post(PLANS, json={"requirements": TRIP}).status_code == 429

    plans.http.app.dependency_overrides[get_user_id] = uuid.uuid4  # type: ignore[attr-defined]

    for path in ("", "/events", "/versions"):
        assert plans.http.get(f"{PLANS}/{ids[0]}{path}").status_code == 404
    assert plans.http.post(f"{PLANS}/{ids[0]}/retry").status_code == 404


def test_a_job_travels_through_redis_to_the_worker(plans: Harness) -> None:
    """Needs Redis: docker compose up -d --wait"""
    run_id = plans.start()
    settings = TestSettings(test_database_url=plans.url.render_as_string(hide_password=False))
    queue_name = f"test_{uuid.uuid4().hex}"

    async def main() -> str:
        engine = create_async_engine(plans.url)
        worker = asyncio.create_task(serve(settings, fake=True, queue_name=queue_name))
        broker = create_broker(settings.redis_url, queue_name)
        try:
            await asyncio.sleep(1)  # let the worker join the queue
            await TaskiqQueue(broker).send(run_id)
            status = ""
            for _ in range(100):
                status = str(await execute(plans.url, "SELECT status FROM plan_jobs"))
                if status == JobStatus.WAITING_APPROVAL:
                    break
                await asyncio.sleep(0.2)
            return status
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
            async with Redis.from_url(settings.redis_url) as redis:
                await redis.delete(queue_name, f"autoclaim:taskiq:{queue_name}")
            await broker.shutdown()
            await engine.dispose()

    assert run(main()) == "waiting_approval"


def test_the_list_says_where_each_plan_goes_once_it_is_planned(plans: Harness) -> None:
    run_id = plans.start()
    plans.work(run_id)

    [listed] = plans.http.get(PLANS).json()

    assert (listed["run_id"], listed["status"]) == (run_id, "waiting_approval")
    assert (listed["destination"], listed["duration_days"]) == ("Example Town", 3)
    assert (listed["version"], listed["version_status"]) == (1, "draft")
    assert plans.http.delete(f"{PLANS}/{run_id}").status_code == 204
    assert plans.http.get(PLANS).json() == []


class OnePicture:
    def __init__(self) -> None:
        self.queries: list[str] = []

    async def search(self, query: str) -> list[Candidate]:
        self.queries.append(query)
        return [
            Candidate(
                title="Example Lake, Example Town.jpg",
                about="",
                url="https://upload.wikimedia.org/a.jpg",
                page_url="https://commons.wikimedia.org/wiki/File:a.jpg",
                author="Someone",
                license="CC BY 4.0",
                retrieved_at=datetime(2026, 12, 1, tzinfo=UTC),
            )
        ]


def test_pictures_come_only_for_places_they_show(plans: Harness) -> None:
    source = OnePicture()
    plans.app.dependency_overrides[get_photos] = lambda: source
    run_id = plans.start()
    assert plans.http.get(f"{PLANS}/{run_id}/photos").json() == []  # nothing planned yet
    plans.work(run_id)

    [picture] = plans.http.get(f"{PLANS}/{run_id}/photos").json()

    assert (picture["name"], picture["license"]) == ("Example Lake", "CC BY 4.0")
    assert all("Example" in query for query in source.queries)
