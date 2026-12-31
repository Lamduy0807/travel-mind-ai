"""Planning in the background: start a plan, watch its steps, answer and decide."""

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import nullcontext
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Any, Self

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from travelmind.api.dependencies import get_now, get_today, get_user_id
from travelmind.api.guard import SpendGuard, get_guard, get_records
from travelmind.contracts import TripRequirements
from travelmind.db.itineraries import ItineraryStore
from travelmind.db.jobs import ACTIVE, Job, JobStatus, JobStore
from travelmind.db.records import Records
from travelmind.db.retention import delete_plan
from travelmind.extraction import Language
from travelmind.freshness import mark_stale
from travelmind.jobs.queue import JobQueue
from travelmind.limits import PLAN_ESTIMATE
from travelmind.orchestration import Action, Decision
from travelmind.orchestration.replan import MAX_CHANGES, MAX_EDITS
from travelmind.photos import PhotoSource, find_photo
from travelmind.tools.http import ProviderError

# Each plan costs money, so only this many may be in progress at once.
MAX_ACTIVE_PLANS = 3
POLL_SECONDS = 1.0
MAX_PHOTO_PLACES = 20
PHOTO_SECONDS = 40  # what was found by then is kept, and the rest is cached next time
MAX_LISTED = 50  # the newest ones; older plans still open from their address
MAX_STREAM_SECONDS = 900  # the browser reconnects and continues from the last event

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/plans")


class StartPlan(BaseModel):
    """Send either free text or structured requirements."""

    model_config = ConfigDict(extra="forbid")

    text: str | None = Field(default=None, min_length=1, max_length=2000)
    requirements: TripRequirements | None = None
    language: Language = "vi"

    @model_validator(mode="after")
    def _one_kind_of_input(self) -> Self:
        if (self.text is None) == (self.requirements is None):
            raise ValueError("send exactly one of text or requirements")
        return self


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str = Field(min_length=1, max_length=1000)


class PlanOut(BaseModel):
    run_id: str
    status: JobStatus
    error: str | None = None
    cost_usd: Decimal | None = None
    plan: dict[str, Any] | None = None  # question, requirements, itinerary, budget, warnings


class PlanSummary(BaseModel):
    run_id: str
    status: JobStatus
    created_at: datetime
    origin: str | None = None  # not known until the request has been read
    destination: str | None = None
    start_date: date | None = None
    duration_days: int | None = None
    version: int | None = None
    version_status: str | None = None


class PhotoOut(BaseModel):
    """A picture of one place, with what its licence asks to be shown."""

    name: str
    url: str
    page_url: str
    author: str | None
    license: str
    retrieved_at: datetime


class VersionOut(BaseModel):
    version: int
    status: str
    change: str | None
    content: dict[str, Any]


def get_jobs(request: Request) -> JobStore:
    jobs: JobStore = request.app.state.jobs
    return jobs


def get_queue(request: Request) -> JobQueue:
    queue: JobQueue = request.app.state.queue
    return queue


def get_itineraries(request: Request) -> ItineraryStore:
    store: ItineraryStore = request.app.state.itineraries
    return store


def get_photos(request: Request) -> PhotoSource:
    photos: PhotoSource = request.app.state.photos
    return photos


Photos = Annotated[PhotoSource, Depends(get_photos)]
Jobs = Annotated[JobStore, Depends(get_jobs)]
Queue = Annotated[JobQueue, Depends(get_queue)]
Itineraries = Annotated[ItineraryStore, Depends(get_itineraries)]
UserId = Annotated[uuid.UUID, Depends(get_user_id)]
Today = Annotated[date, Depends(get_today)]
Now = Annotated[datetime, Depends(get_now)]
Guard = Annotated[SpendGuard, Depends(get_guard)]
Log = Annotated[Records, Depends(get_records)]


async def _send(queue: JobQueue, run_id: str) -> None:
    try:
        async with asyncio.timeout(5):
            await queue.send(run_id)
    except Exception as error:  # the job is saved, and the worker picks it up later
        logger.warning("could not reach the queue: %s", type(error).__name__)


async def _own_job(jobs: JobStore, user_id: uuid.UUID, run_id: str) -> Job:
    job = await jobs.get(user_id, run_id)
    if job is None:  # someone else's plan looks the same as no plan
        raise HTTPException(404, "plan not found")
    return job


def _out(job: Job, now: datetime | None = None) -> PlanOut:
    return PlanOut(
        run_id=job.run_id,
        status=job.status,
        error=job.error,
        cost_usd=job.cost_usd,
        plan=mark_stale(job.snapshot, now=now or datetime.now(UTC)) if job.snapshot else None,
    )


async def _check_capacity(jobs: JobStore, user_id: uuid.UUID) -> None:
    if await jobs.active_count(user_id) >= MAX_ACTIVE_PLANS:
        raise HTTPException(429, f"at most {MAX_ACTIVE_PLANS} plans can be in progress at once")


async def _queue_more(
    jobs: JobStore,
    queue: JobQueue,
    user_id: uuid.UUID,
    run_id: str,
    expected: JobStatus,
    command: dict[str, Any] | None,
    guard: SpendGuard | None,  # None for work that calls no model
) -> PlanOut:
    await _check_capacity(jobs, user_id)
    async with guard.allow(user_id, PLAN_ESTIMATE) if guard else nullcontext():
        if not await jobs.submit(user_id, run_id, expected=expected, command=command):
            raise HTTPException(409, f"the plan is no longer {expected.value}")
    await _send(queue, run_id)
    return _out(await _own_job(jobs, user_id, run_id))


@router.post("", status_code=202, response_model=PlanOut)
async def start_plan(
    body: StartPlan,
    jobs: Jobs,
    queue: Queue,
    user_id: UserId,
    today: Today,
    guard: Guard,
    log: Log,
) -> PlanOut:
    """Returns at once. A live plan takes a minute or two and costs about US$0.11."""
    command: dict[str, Any] = {"type": "start", "language": body.language}
    if body.requirements is not None:
        try:
            trip = TripRequirements.for_new_trip(body.requirements.model_dump(), today=today)
        except ValidationError as error:
            raise HTTPException(422, [e["msg"] for e in error.errors()]) from error
        command["requirements"] = trip.model_dump(mode="json")
    else:
        command["text"] = body.text
    await _check_capacity(jobs, user_id)
    run_id = uuid.uuid4().hex
    async with guard.allow(user_id, PLAN_ESTIMATE):
        await jobs.create(user_id, run_id, command)
    await log.log("plan_started", user_id, run_id)
    await _send(queue, run_id)
    return _out(await _own_job(jobs, user_id, run_id))


@router.get("", response_model=list[PlanSummary])
async def list_plans(jobs: Jobs, user_id: UserId) -> list[PlanSummary]:
    """Your own plans, newest first."""
    found = []
    for plan in await jobs.recent(user_id, limit=MAX_LISTED):
        trip = plan.requirements or {}
        found.append(
            PlanSummary(
                run_id=plan.run_id,
                status=plan.status,
                created_at=plan.created_at,
                origin=trip.get("origin"),
                destination=trip.get("destination"),
                start_date=trip.get("start_date"),
                duration_days=trip.get("duration_days"),
                version=plan.version,
                version_status=plan.version_status,
            )
        )
    return found


@router.get("/{run_id}", response_model=PlanOut)
async def get_plan(run_id: str, jobs: Jobs, user_id: UserId, now: Now) -> PlanOut:
    return _out(await _own_job(jobs, user_id, run_id), now)


@router.post("/{run_id}/answer", status_code=202, response_model=PlanOut)
async def answer_question(
    run_id: str,
    body: Answer,
    jobs: Jobs,
    queue: Queue,
    user_id: UserId,
    guard: Guard,
    log: Log,
) -> PlanOut:
    job = await _own_job(jobs, user_id, run_id)
    if job.status is not JobStatus.WAITING_ANSWER or job.snapshot is None:
        raise HTTPException(409, "the plan has not asked a question")
    expect = job.snapshot.get("questions_asked", 0)
    command = {"type": "answer", "answer": body.answer, "expect": expect}
    out = await _queue_more(jobs, queue, user_id, run_id, JobStatus.WAITING_ANSWER, command, guard)
    await log.log("plan_answered", user_id, run_id)
    return out


@router.post("/{run_id}/decision", status_code=202, response_model=PlanOut)
async def decide(
    run_id: str,
    body: Decision,
    jobs: Jobs,
    queue: Queue,
    user_id: UserId,
    guard: Guard,
    log: Log,
) -> PlanOut:
    """Approve, reject, change or edit the version on offer."""
    job = await _own_job(jobs, user_id, run_id)
    if job.status is not JobStatus.WAITING_APPROVAL or job.snapshot is None:
        raise HTTPException(409, "there is no plan waiting for a decision")
    if body.action is Action.CHANGE and job.snapshot.get("changes", 0) >= MAX_CHANGES:
        raise HTTPException(409, f"at most {MAX_CHANGES} changes; approve or reject the plan")
    if body.action is Action.EDIT and job.snapshot.get("edits", 0) >= MAX_EDITS:
        raise HTTPException(409, f"at most {MAX_EDITS} edits; approve or reject the plan")
    command = {
        "type": "decision",
        "decision": body.model_dump(mode="json"),
        "expect": job.snapshot["version"],
    }
    paid = guard if body.action is Action.CHANGE else None  # nothing else asks a model
    out = await _queue_more(jobs, queue, user_id, run_id, JobStatus.WAITING_APPROVAL, command, paid)
    await log.log(f"plan_{body.action.value}_asked", user_id, run_id)
    return out


@router.post("/{run_id}/retry", status_code=202, response_model=PlanOut)
async def retry(
    run_id: str, jobs: Jobs, queue: Queue, user_id: UserId, guard: Guard, log: Log
) -> PlanOut:
    """Continue a failed plan from its last finished step."""
    await _own_job(jobs, user_id, run_id)
    out = await _queue_more(jobs, queue, user_id, run_id, JobStatus.FAILED, None, guard)
    await log.log("plan_retried", user_id, run_id)
    return out


@router.delete("/{run_id}", status_code=204)
async def delete(run_id: str, request: Request, jobs: Jobs, user_id: UserId, log: Log) -> None:
    """Removes the plan, its versions and its saved progress. It cannot be undone."""
    await _own_job(jobs, user_id, run_id)
    if not await delete_plan(request.app.state.engine, user_id, run_id):
        raise HTTPException(409, "wait until the plan stops before deleting it")
    await log.log("plan_deleted", user_id, run_id)


@router.get("/{run_id}/versions", response_model=list[VersionOut])
async def versions(
    run_id: str, jobs: Jobs, store: Itineraries, user_id: UserId, now: Now
) -> list[VersionOut]:
    await _own_job(jobs, user_id, run_id)
    return [
        VersionOut(**vars(v) | {"content": mark_stale(v.content, now=now)})
        for v in await store.versions(user_id, run_id)
    ]


def _places(snapshot: dict[str, Any]) -> tuple[list[str], str]:
    data = (snapshot.get("activities") or {}).get("data") or {}
    found = [*data.get("activities", []), *data.get("unlocated", [])]
    destination = (snapshot.get("requirements") or {}).get("destination")
    names = list(dict.fromkeys(a["name"] for a in found))[:MAX_PHOTO_PLACES]
    return (names, destination) if destination else ([], "")


@router.get("/{run_id}/photos", response_model=list[PhotoOut])
async def photos(run_id: str, jobs: Jobs, source: Photos, user_id: UserId) -> list[PhotoOut]:
    """Pictures for the plan's places. Only their names and the destination are sent out.

    A place with no picture that clearly shows it is left out.
    """
    job = await _own_job(jobs, user_id, run_id)
    names, destination = _places(job.snapshot or {})
    found: list[PhotoOut] = []
    try:
        async with asyncio.timeout(PHOTO_SECONDS):
            for name in names:
                picture = await find_photo(source, name, destination)
                if picture:
                    found.append(
                        PhotoOut(
                            name=name,
                            url=str(picture.url),
                            page_url=str(picture.page_url),
                            author=picture.author,
                            license=picture.license,
                            retrieved_at=picture.retrieved_at,
                        )
                    )
    except (TimeoutError, ProviderError) as error:  # the plan is fine without pictures
        logger.warning("pictures: %s", type(error).__name__)
    return found


def _sse(event: str, data: dict[str, Any], event_id: int | None = None) -> str:
    prefix = f"id: {event_id}\n" if event_id is not None else ""
    return f"{prefix}event: {event}\ndata: {json.dumps(data)}\n\n"


async def _stream(
    jobs: JobStore, user_id: uuid.UUID, run_id: str, after: int
) -> AsyncIterator[str]:
    """Every step so far and then new ones, until the plan stops working."""
    for _ in range(int(MAX_STREAM_SECONDS / POLL_SECONDS)):
        # Status first: events written before it changed are then certain to be included.
        job = await _own_job(jobs, user_id, run_id)
        for event in await jobs.events(user_id, run_id, after=after):
            after = event.id
            yield _sse("step", {"step": event.step, "status": event.status}, event.id)
        if job.status not in ACTIVE:
            yield _sse("status", {"status": job.status.value, "error": job.error})
            return
        yield ": waiting\n\n"
        await asyncio.sleep(POLL_SECONDS)


@router.get("/{run_id}/events")
async def events(
    run_id: str,
    jobs: Jobs,
    user_id: UserId,
    last_event_id: Annotated[int, Header(ge=0)] = 0,
) -> StreamingResponse:
    """Live progress as server-sent events."""
    await _own_job(jobs, user_id, run_id)
    return StreamingResponse(
        _stream(jobs, user_id, run_id, last_event_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )
