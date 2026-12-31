"""Spending limit, audit log, deleting data and request limits. No live calls."""

import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import create_async_engine

from tests.integration.conftest import execute
from tests.integration.test_auth import PASSWORD, TRIP, Site, login
from tests.integration.test_database import alembic_config
from tests.integration.test_plans import Harness, Queue
from travelmind.db.jobs import JobStatus, JobStore
from travelmind.db.records import Records
from travelmind.db.retention import LEFT_TOO_LONG, purge
from travelmind.runtime import run

PLANS = "/api/v1/plans"


def on_database(url: URL, work: Any) -> Any:
    async def main() -> Any:
        engine = create_async_engine(url)
        try:
            return await work(engine)
        finally:
            await engine.dispose()

    return run(main())


def count(url: URL, sql: str) -> Any:
    return run(execute(url, sql))


def checkpoints(url: URL, run_id: str) -> int:
    assert run_id.isalnum()
    return int(count(url, f"SELECT count(*) FROM checkpoints WHERE thread_id = '{run_id}'"))  # noqa: S608


@pytest.fixture
def signed_in(empty_database: URL) -> Iterator[tuple[Site, Harness]]:
    command.upgrade(alembic_config(empty_database), "head")
    site = Site(empty_database)
    user_id = site.account("an@example.com")
    with TestClient(site.app, base_url="http://localhost") as http:
        assert login(http, "an@example.com").status_code == 200
        site.user_id = user_id
        yield site, Harness(http, empty_database, Queue(), site.app)


def spend(site: Site, amount: str, *, ago: timedelta = timedelta()) -> None:
    async def work(engine: Any) -> None:
        at = datetime.now(UTC) - ago
        await Records(engine).add_spend(site.user_id, Decimal(amount), at=at)

    on_database(site.url, work)


def test_no_new_paid_work_once_the_daily_limit_is_reached(
    signed_in: tuple[Site, Harness],
) -> None:
    site, plans = signed_in
    spend(site, "0.30", ago=timedelta(hours=25))  # yesterday does not count
    spend(site, "0.29")
    first = plans.start()  # 0.29 + 0.11 is exactly the limit of 0.40

    reply = plans.http.post(PLANS, json={"requirements": TRIP})

    assert reply.status_code == 429
    assert "daily spending limit" in reply.json()["detail"]
    text = {"text": "a trip to Example Town"}
    assert plans.http.post("/api/v1/trips", json=text).status_code == 429
    assert plans.http.get(f"{PLANS}/{first}").status_code == 200  # reading stays free


def test_approving_is_free_but_a_change_is_not(signed_in: tuple[Site, Harness]) -> None:
    site, plans = signed_in
    run_id = plans.start()
    plans.work(run_id)
    spend(site, "0.40")

    change = {"action": "change", "text": "less walking"}
    assert plans.http.post(f"{PLANS}/{run_id}/decision", json=change).status_code == 429
    approve = {"action": "approve"}
    assert plans.http.post(f"{PLANS}/{run_id}/decision", json=approve).status_code == 202


def test_a_workers_cost_counts_and_outlives_the_plan(signed_in: tuple[Site, Harness]) -> None:
    site, plans = signed_in
    run_id = plans.start()

    async def finish(engine: Any) -> None:
        jobs = JobStore(engine)
        await jobs.finish(run_id, JobStatus.DONE, cost_usd=Decimal("0.35"))
        await jobs.finish(run_id, JobStatus.DONE, cost_usd=Decimal("0"))

    on_database(site.url, finish)
    assert plans.http.delete(f"{PLANS}/{run_id}").status_code == 204

    yesterday = datetime.now(UTC) - timedelta(days=1)
    spent = on_database(
        site.url, lambda engine: Records(engine).spent_since(site.user_id, yesterday)
    )
    assert spent == Decimal("0.35")


def test_deleting_a_plan_removes_everything_saved_for_it(
    signed_in: tuple[Site, Harness],
) -> None:
    site, plans = signed_in
    run_id = plans.start()
    assert plans.http.delete(f"{PLANS}/{run_id}").status_code == 409  # still being worked on
    plans.work(run_id)
    assert checkpoints(site.url, run_id) > 0

    assert plans.http.delete(f"{PLANS}/{run_id}").status_code == 204

    assert plans.http.get(f"{PLANS}/{run_id}").status_code == 404
    assert checkpoints(site.url, run_id) == 0
    for table in ("plan_jobs", "plan_events", "itinerary_versions", "checkpoint_blobs"):
        assert count(site.url, f"SELECT count(*) FROM {table}") == 0, table  # noqa: S608


def test_only_the_owner_can_delete(signed_in: tuple[Site, Harness]) -> None:
    site, plans = signed_in
    run_id = plans.start()
    plans.work(run_id)
    trip = plans.http.post("/api/v1/trips", json={"requirements": TRIP}).json()["trip"]["id"]
    site.account("binh@example.com")
    binh = site.browser(plans.http, "binh@example.com")

    assert binh.delete(f"{PLANS}/{run_id}").status_code == 404
    assert binh.delete(f"/api/v1/trips/{trip}").status_code == 404

    assert plans.http.delete(f"/api/v1/trips/{trip}").status_code == 204
    assert plans.http.get(f"/api/v1/trips/{trip}").status_code == 404
    assert plans.http.get(f"{PLANS}/{run_id}").status_code == 200


def test_old_data_is_removed_and_recent_data_kept(
    signed_in: tuple[Site, Harness], tmp_path: Path
) -> None:
    site, plans = signed_in
    old_plan, new_plan = plans.start(), plans.start()
    plans.work(old_plan)
    plans.work(new_plan)
    spend(site, "0.01", ago=timedelta(days=91))
    spend(site, "0.01")
    age = f"now() - interval '91 days' WHERE run_id = '{old_plan}'"
    for table, column in (("plan_jobs", "updated_at"), ("plan_events", "created_at")):
        run(execute(site.url, f"UPDATE {table} SET {column} = {age}"))  # noqa: S608
    for days in (91, 366):
        at = f"now() - interval '{days} days'"
        sql = f"INSERT INTO audit_events (action, created_at) VALUES ('old{days}', {at})"  # noqa: S608
        run(execute(site.url, sql))
    old_file = tmp_path / "old.json"
    old_file.write_text(json.dumps({}), encoding="utf-8")

    def purge_today(engine: Any) -> Any:
        return purge(engine, now=datetime.now(UTC), cache_dir=tmp_path)

    gone = on_database(site.url, purge_today)
    assert set(on_database(site.url, purge_today).values()) == {0}  # repeating does no harm

    assert gone["spending entries"] == 1
    assert gone["audit events"] == 1
    assert gone["progress steps"] > 0
    assert gone["cached map replies"] == 0
    assert gone["ended sessions"] == 1  # the test's sign-in was dated a month ago
    assert login(plans.http, "an@example.com").status_code == 200
    assert count(site.url, "SELECT count(*) FROM audit_events WHERE action = 'old91'") == 1
    assert (checkpoints(site.url, old_plan), checkpoints(site.url, new_plan) > 0) == (0, True)
    old = plans.get(old_plan)
    assert (old["status"], old["error"]) == ("failed", LEFT_TOO_LONG)
    assert old["plan"] is not None  # the plan itself stays until it is deleted
    assert plans.get(new_plan)["status"] == "waiting_approval"

    much_later = datetime.now(UTC) + timedelta(days=91)
    on_database(site.url, lambda engine: purge(engine, now=much_later, cache_dir=tmp_path))
    assert not old_file.exists()


def test_the_audit_log_says_who_did_what_without_personal_data(
    signed_in: tuple[Site, Harness],
) -> None:
    site, plans = signed_in
    run_id = plans.start({"text": "a secret wish for Example Town"})
    login(plans.http, "an@example.com", "wrong but long enough")
    login(plans.http, "nobody@example.com")

    events = on_database(site.url, lambda engine: Records(engine).recent())

    actions = [event.action for event in reversed(events)]
    assert actions == ["login", "plan_started", "login_failed", "login_failed"]
    assert events[-2].subject == run_id
    assert events[0].user_id is None  # an unknown email is not written down
    written = str(events)
    for private in ("example.com", "secret wish", PASSWORD, "wrong but long"):
        assert private not in written


def test_one_address_cannot_try_many_accounts(signed_in: tuple[Site, Harness]) -> None:
    plans = signed_in[1]
    for number in range(20):
        login(plans.http, f"guess{number}@example.com")

    assert login(plans.http, "another@example.com").status_code == 429


def test_too_many_and_too_large_requests_are_refused(signed_in: tuple[Site, Harness]) -> None:
    site, plans = signed_in

    big = plans.http.post(PLANS, json={"text": "x" * 70_000})
    assert big.status_code == 413

    def chunks() -> Iterator[bytes]:
        yield b"{}"

    assert plans.http.post(PLANS, content=chunks()).status_code == 411

    site.app.state.limiter.limit = 0
    assert plans.http.get("/api/v1/auth/me").status_code == 429
    assert plans.http.get(f"{PLANS}/{uuid.uuid4().hex}").status_code == 429
