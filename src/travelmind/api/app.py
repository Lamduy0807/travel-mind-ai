"""The API. Everything except signing in needs a signed-in user.

uv run uvicorn travelmind.api.app:app
"""

import os
import time
import uuid
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager, nullcontext
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import anthropic
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from starlette.middleware.base import RequestResponseEndpoint
from starlette.middleware.trustedhost import TrustedHostMiddleware

from travelmind.agents import ResearchAgent
from travelmind.api import auth, plans
from travelmind.api.dependencies import get_today, get_user_id
from travelmind.api.guard import SpendGuard, get_guard, get_records
from travelmind.api.schemas import (
    AgentRunOut,
    CreateTrip,
    CreateTripReply,
    Previous,
    SourceOut,
    TripOut,
)
from travelmind.config import Settings
from travelmind.contracts import TripRequirements
from travelmind.db.itineraries import ItineraryStore
from travelmind.db.jobs import JobStore
from travelmind.db.models import AgentRun, SourceRow, Trip
from travelmind.db.records import Records
from travelmind.db.retention import delete_trip
from travelmind.db.users import UserStore
from travelmind.extraction import Extraction, extract_requirements
from travelmind.jobs.queue import TaskiqQueue, create_broker
from travelmind.limits import EXTRACTION_ESTIMATE, RESEARCH_ESTIMATE, RequestLimiter
from travelmind.llm import CallRecord, ClaudeClient, LLMClient, LLMError, UsageLog
from travelmind.tools import ClaudeWebSearch, SearchProvider
from travelmind.tools.http import JsonClient
from travelmind.tools.photos import CommonsPhotos

# Far more than a person at the web page needs; it only stops a runaway script.
REQUESTS_PER_MINUTE = 300
MAX_BODY_BYTES = 64 * 1024


@dataclass
class Services:
    """What one request needs to do paid work. `usage` collects what it cost."""

    llm: LLMClient
    search: SearchProvider
    usage: UsageLog


# The same folder the worker caches map replies in.
CACHE = Path(__file__).resolve().parents[3] / ".cache" / "http"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings or Settings()
    app.state.settings = settings
    engine = create_async_engine(settings.database_url(), pool_pre_ping=True)
    app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
    app.state.jobs = JobStore(engine)
    app.state.users = UserStore(engine)
    app.state.engine = engine
    app.state.records = Records(engine)
    app.state.guard = SpendGuard(app.state.records, app.state.jobs, settings.daily_spend_limit_usd)
    app.state.itineraries = ItineraryStore(settings.database_url())
    app.state.photos = CommonsPhotos(JsonClient(cache_dir=CACHE))
    broker = create_broker(settings.redis_url)  # connects only when a job is sent
    app.state.queue = TaskiqQueue(broker)
    yield
    await broker.shutdown()
    await app.state.itineraries.close()
    await engine.dispose()


def get_services(request: Request) -> Services:
    settings: Settings = request.app.state.settings
    key = settings.anthropic_api_key
    usage = UsageLog()
    client = ClaudeClient(
        anthropic.AsyncAnthropic(
            api_key=key.get_secret_value() if key and key.get_secret_value() else None,
            timeout=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        ),
        model=settings.llm_model,
        effort=settings.llm_effort,
        usage=usage,
    )
    return Services(llm=client, search=ClaudeWebSearch(client), usage=usage)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessions() as session:
        yield session


Db = Annotated[AsyncSession, Depends(get_session)]
Paid = Annotated[Services, Depends(get_services)]
UserId = Annotated[uuid.UUID, Depends(get_user_id)]
Today = Annotated[date, Depends(get_today)]
Guard = Annotated[SpendGuard, Depends(get_guard)]
Log = Annotated[Records, Depends(get_records)]


def _run_row(
    *,
    user_id: uuid.UUID,
    trip_id: uuid.UUID | None,
    agent_name: str,
    status: str,
    duration_ms: int,
    calls: Sequence[CallRecord],
    warnings: Sequence[str] = (),
) -> AgentRun:
    costs = [call.cost_usd for call in calls]
    known = [cost for cost in costs if cost is not None]
    return AgentRun(
        id=uuid.uuid4(),
        user_id=user_id,
        trip_id=trip_id,
        agent_name=agent_name,
        status=status,
        duration_ms=duration_ms,
        model=calls[-1].model if calls else None,
        input_tokens=sum(call.input_tokens for call in calls),
        output_tokens=sum(call.output_tokens for call in calls),
        web_searches=sum(call.web_searches for call in calls),
        cost_usd=sum(known, Decimal(0)) if len(known) == len(costs) else None,
        warnings=list(warnings),
        facts=[],
    )


async def _own_trip(session: AsyncSession, trip_id: uuid.UUID, user_id: uuid.UUID) -> Trip:
    trip = await session.get(Trip, trip_id)
    # Someone else's trip looks the same as no trip.
    if trip is None or trip.user_id != user_id:
        raise HTTPException(404, "trip not found")
    return trip


def create_app(settings: Settings | None = None) -> FastAPI:
    # Set on a server to the name people type. Read from the environment alone, because the app must
    # be importable without the other settings.
    public_host = os.environ.get("PUBLIC_HOST")
    app = FastAPI(
        title="TravelMind AI",
        lifespan=lifespan,
        # A server that others can reach does not describe itself to them.
        openapi_url=None if public_host else "/openapi.json",
    )
    app.state.settings = settings
    # Stops other websites from reaching this server by pointing their own name at it.
    hosts = ["localhost", "127.0.0.1", *([public_host] if public_host else [])]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)
    app.state.throttle = auth.LoginThrottle()
    app.state.limiter = RequestLimiter(REQUESTS_PER_MINUTE, 60)

    @app.middleware("http")
    async def limit_requests(request: Request, call_next: RequestResponseEndpoint) -> Response:
        client = request.client.host if request.client else "unknown"
        if not request.app.state.limiter.allow(client, time.monotonic()):
            return JSONResponse({"detail": "too many requests; slow down"}, status_code=429)
        size = request.headers.get("content-length", "0")
        # A body of unstated length is refused too, or the limit would be easy to get around.
        if "transfer-encoding" in request.headers or not size.isdigit():
            return JSONResponse({"detail": "the request needs a length"}, status_code=411)
        if int(size) > MAX_BODY_BYTES:
            return JSONResponse({"detail": "the request is too large"}, status_code=413)
        return await call_next(request)

    @app.middleware("http")
    async def refuse_other_sites(request: Request, call_next: RequestResponseEndpoint) -> Response:
        # Browsers say where a request came from. Only this app's own pages may change anything.
        source = request.headers.get("sec-fetch-site")
        changes = request.method not in ("GET", "HEAD", "OPTIONS")
        if changes and source in ("cross-site", "same-site"):
            return JSONResponse({"detail": "request from another site"}, status_code=403)
        return await call_next(request)

    @app.post("/api/v1/trips", response_model=CreateTripReply)
    async def create_trip(
        body: CreateTrip,
        response: Response,
        session: Db,
        services: Paid,
        user_id: UserId,
        today: Today,
        guard: Guard,
        log: Log,
    ) -> CreateTripReply:
        """Create a trip from free text (costs a little) or from structured requirements."""
        paid = (
            guard.allow(user_id, EXTRACTION_ESTIMATE, services.usage)
            if body.requirements is None
            else nullcontext()
        )
        async with paid:
            reply = await _make_trip(body, response, session, services, user_id, today)
        if reply.trip is not None:
            await log.log("trip_created", user_id, str(reply.trip.id))
        return reply

    async def _make_trip(
        body: CreateTrip,
        response: Response,
        session: AsyncSession,
        services: Services,
        user_id: uuid.UUID,
        today: date,
    ) -> CreateTripReply:
        language = body.language
        run: AgentRun | None = None
        if body.requirements is not None:
            try:
                requirements = TripRequirements.for_new_trip(
                    body.requirements.model_dump(), today=today
                )
            except ValidationError as error:
                raise HTTPException(422, [e["msg"] for e in error.errors()]) from error
        else:
            assert body.text is not None  # noqa: S101 - guaranteed by CreateTrip
            previous = None
            if body.previous is not None:
                previous = Extraction(
                    draft=body.previous.draft,
                    requirements=None,
                    missing=tuple(body.previous.missing),
                    invalid=tuple(body.previous.invalid),
                )
            started = time.perf_counter()
            try:
                result = await extract_requirements(
                    services.llm, body.text, today=today, previous=previous
                )
            except LLMError as error:
                session.add(
                    _run_row(
                        user_id=user_id,
                        trip_id=None,
                        agent_name="extract_requirements",
                        status="failed",
                        duration_ms=round((time.perf_counter() - started) * 1000),
                        calls=services.usage.records,
                        warnings=[str(error)],
                    )
                )
                await session.commit()
                raise HTTPException(502, str(error)) from error
            run = _run_row(
                user_id=user_id,
                trip_id=None,
                agent_name="extract_requirements",
                status="success" if result.requirements else "needs_input",
                duration_ms=round((time.perf_counter() - started) * 1000),
                calls=services.usage.records,
            )
            if result.requirements is None:
                session.add(run)
                await session.commit()
                return CreateTripReply(
                    status="needs_input",
                    question=result.question,
                    previous=Previous(
                        draft=result.draft,
                        missing=list(result.missing),
                        invalid=list(result.invalid),
                    ),
                )
            requirements = result.requirements
            language = result.draft.language

        trip = Trip(
            id=uuid.uuid4(),
            user_id=user_id,
            status="draft",
            language=language,
            requirements=requirements.model_dump(mode="json"),
        )
        session.add(trip)
        if run is not None:
            await session.flush()
            run.trip_id = trip.id
            session.add(run)
        await session.commit()
        await session.refresh(trip)
        response.status_code = 201
        return CreateTripReply(status="created", trip=TripOut.model_validate(trip))

    @app.get("/api/v1/trips/{trip_id}", response_model=TripOut)
    async def get_trip(trip_id: uuid.UUID, session: Db, user_id: UserId) -> Trip:
        return await _own_trip(session, trip_id, user_id)

    @app.post("/api/v1/trips/{trip_id}/research", response_model=AgentRunOut)
    async def research_trip(
        trip_id: uuid.UUID, session: Db, services: Paid, user_id: UserId, guard: Guard
    ) -> AgentRun:
        """Research the destination. Costs about US$0.03 and takes around 30 seconds."""
        trip = await _own_trip(session, trip_id, user_id)
        requirements = TripRequirements.model_validate(trip.requirements)
        language = trip.language
        await session.commit()  # do not hold a transaction open while the agent works

        async with guard.allow(user_id, RESEARCH_ESTIMATE, services.usage):
            result = await ResearchAgent(services.llm, services.search).run(
                requirements, language=language
            )
        run = _run_row(
            user_id=user_id,
            trip_id=trip_id,
            agent_name=result.agent_name,
            status=result.status.value,
            duration_ms=result.execution_time_ms,
            calls=services.usage.records,
            warnings=result.warnings,
        )
        run.facts = [fact.model_dump(mode="json") for fact in result.facts]
        session.add(run)
        await session.flush()
        session.add_all(
            SourceRow(
                trip_id=trip_id,
                agent_run_id=run.id,
                key=source.id,
                type=source.type.value,
                title=source.title,
                url=str(source.url) if source.url else None,
                retrieved_at=source.retrieved_at,
                published_on=source.published_on,
                expires_at=source.expires_at,
            )
            for source in result.sources
        )
        trip = await _own_trip(session, trip_id, user_id)
        if result.facts:
            trip.status = "researched"
        await session.commit()
        await session.refresh(run)
        return run

    @app.delete("/api/v1/trips/{trip_id}", status_code=204)
    async def remove_trip(trip_id: uuid.UUID, request: Request, user_id: UserId, log: Log) -> None:
        """Removes the trip, its run records and sources. It cannot be undone."""
        if not await delete_trip(request.app.state.engine, user_id, trip_id):
            raise HTTPException(404, "trip not found")
        await log.log("trip_deleted", user_id, str(trip_id))

    @app.get("/api/v1/trips/{trip_id}/sources", response_model=list[SourceOut])
    async def get_sources(trip_id: uuid.UUID, session: Db, user_id: UserId) -> Sequence[SourceRow]:
        await _own_trip(session, trip_id, user_id)
        rows = await session.scalars(
            select(SourceRow)
            .where(SourceRow.trip_id == trip_id)
            .order_by(SourceRow.agent_run_id, SourceRow.key)
        )
        return rows.all()

    @app.get("/api/v1/agents/runs/{run_id}", response_model=AgentRunOut)
    async def get_run(run_id: uuid.UUID, session: Db, user_id: UserId) -> AgentRun:
        run = await session.get(AgentRun, run_id)
        if run is None or run.user_id != user_id:
            raise HTTPException(404, "agent run not found")
        return run

    app.include_router(auth.router)
    app.include_router(plans.router)
    return app


app = create_app()
