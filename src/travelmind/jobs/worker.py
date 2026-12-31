"""The worker: takes job ids from Redis and runs them. Start it with scripts/worker.py."""

import asyncio
import logging
from contextlib import suppress
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import anthropic
from sqlalchemy.ext.asyncio import create_async_engine
from taskiq.acks import AcknowledgeType
from taskiq.api import run_receiver_task

from travelmind.config import Settings
from travelmind.db.itineraries import ItineraryStore
from travelmind.db.jobs import Job, JobStore
from travelmind.db.retention import purge
from travelmind.fakes import demo_llm, demo_maps, demo_search
from travelmind.jobs.execute import Run, execute_job
from travelmind.jobs.queue import QUEUE_NAME, TASK_NAME, TaskiqQueue, create_broker
from travelmind.llm import ClaudeClient, UsageLog
from travelmind.orchestration import TripWorkflow, open_checkpointer
from travelmind.tools import ClaudeWebSearch
from travelmind.tools.http import JsonClient
from travelmind.tools.maps import OsmMaps

MAX_PARALLEL_JOBS = 2
SWEEP_SECONDS = 15
PURGE_SECONDS = 24 * 3600
VIETNAM = timezone(timedelta(hours=7))
CACHE = Path(__file__).resolve().parents[3] / ".cache" / "http"

logger = logging.getLogger(__name__)


async def serve(settings: Settings, *, fake: bool = False, queue_name: str = QUEUE_NAME) -> None:
    """Runs until cancelled. `fake` uses made-up answers and costs nothing."""
    url = settings.database_url()
    engine = create_async_engine(url, pool_pre_ping=True)
    jobs, store = JobStore(engine), ItineraryStore(url)
    broker = create_broker(settings.redis_url, queue_name)
    queue = TaskiqQueue(broker)
    maps = OsmMaps(JsonClient(cache_dir=CACHE))
    key = settings.anthropic_api_key

    async with open_checkpointer(url) as checkpointer:

        def make_run(job: Job) -> Run:
            if fake:
                workflow = TripWorkflow(
                    demo_llm(), demo_search(), demo_maps(), checkpointer,
                    store=store, user_id=job.user_id,
                )  # fmt: skip
                return Run(workflow)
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
            workflow = TripWorkflow(
                client, ClaudeWebSearch(client), maps, checkpointer,
                store=store, user_id=job.user_id,
            )  # fmt: skip
            return Run(workflow, usage)

        async def run_plan(run_id: str) -> None:
            today = datetime.now(VIETNAM).date()
            await execute_job(run_id, jobs=jobs, make_run=make_run, today=today)

        async def sweep() -> None:
            while True:
                with suppress(Exception):
                    for run_id in await jobs.take_stale():
                        await queue.send(run_id)
                await asyncio.sleep(SWEEP_SECONDS)

        async def clean_up() -> None:
            while True:
                try:
                    gone = await purge(engine, now=datetime.now(UTC), cache_dir=CACHE)
                    logger.info("removed old data: %s", gone)
                except Exception as error:  # tried again next time
                    logger.warning("could not remove old data: %s", type(error).__name__)
                await asyncio.sleep(PURGE_SECONDS)

        broker.register_task(run_plan, task_name=TASK_NAME)
        await broker.startup()
        sweeper = asyncio.create_task(sweep())
        cleaner = asyncio.create_task(clean_up())
        logger.info("worker ready%s", " (made-up answers)" if fake else "")
        try:
            # Acknowledged on receipt: the database, not Redis, recovers unfinished jobs.
            await run_receiver_task(
                broker,
                max_async_tasks=MAX_PARALLEL_JOBS,
                ack_time=AcknowledgeType.WHEN_RECEIVED,
            )
        finally:
            sweeper.cancel()
            cleaner.cancel()
            await broker.shutdown()
            await store.close()
            await engine.dispose()
