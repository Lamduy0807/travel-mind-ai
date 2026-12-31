"""Failures from §11.3 that no other test demonstrates end to end. No live calls.

See docs/failure-recovery.md for all of them.
"""

import asyncio
from contextlib import suppress
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from tests.integration.conftest import execute
from tests.integration.test_plans import TODAY, Harness, plans
from tests.integration.test_workflow import AGENT_PURPOSES, RoutedLLM
from travelmind.api.dependencies import get_now
from travelmind.db.itineraries import ItineraryStore
from travelmind.db.jobs import Job, JobStore
from travelmind.fakes import demo_maps, demo_search
from travelmind.freshness import OLD_PRICES
from travelmind.jobs.execute import Run, execute_job
from travelmind.orchestration import TripWorkflow, open_checkpointer
from travelmind.runtime import run

__all__ = ["plans"]  # the fixture
pytestmark = pytest.mark.failure


def test_a_worker_killed_in_the_middle_finishes_the_plan_later(plans: Harness) -> None:
    run_id = plans.start()
    dying = RoutedLLM(stuck="plan_itinerary")  # stops here, after the four agents have finished

    async def kill_it() -> None:
        engine = create_async_engine(plans.url)
        store = ItineraryStore(plans.url)
        async with open_checkpointer(plans.url) as saver:

            def make_run(job: Job) -> Run:
                workflow = TripWorkflow(
                    dying, demo_search(), demo_maps(), saver, store=store, user_id=job.user_id
                )
                return Run(workflow)

            worker = asyncio.create_task(
                execute_job(run_id, jobs=JobStore(engine), make_run=make_run, today=TODAY)
            )
            async with asyncio.timeout(30):
                while len(dying.requests) < len(AGENT_PURPOSES) - 1:  # noqa: ASYNC110
                    await asyncio.sleep(0.05)
                await asyncio.sleep(0.5)
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
        await store.close()
        await engine.dispose()

    run(kill_it())
    assert plans.get(run_id)["status"] == "running"  # nobody told the database
    asyncio.run(execute(plans.url, "UPDATE plan_jobs SET updated_at = now() - interval '1 hour'"))

    second = plans.work(run_id)  # what the sweep in the next worker leads to

    assert [request.purpose for request in second.requests] == ["plan_itinerary"]
    assert plans.get(run_id)["status"] == "waiting_approval"


def test_an_old_plan_is_shown_with_a_warning(plans: Harness) -> None:
    run_id = plans.start()
    plans.work(run_id)
    app = plans.http.app
    assert OLD_PRICES not in plans.get(run_id)["plan"]["warnings"]

    later = datetime.now(UTC) + timedelta(days=8)
    app.dependency_overrides[get_now] = lambda: later  # type: ignore[attr-defined]

    assert OLD_PRICES in plans.get(run_id)["plan"]["warnings"]
    versions = plans.http.get(f"/api/v1/plans/{run_id}/versions").json()
    assert OLD_PRICES in versions[0]["content"]["warnings"]


def test_a_job_that_keeps_dying_is_given_up(plans: Harness) -> None:
    run_id = plans.start()
    asyncio.run(execute(plans.url, "UPDATE plan_jobs SET attempts = 3"))

    model = plans.work(run_id)

    failed = plans.get(run_id)
    assert (failed["status"], failed["error"]) == ("failed", "it kept stopping before finishing")
    assert model.requests == []  # nothing more is paid for
