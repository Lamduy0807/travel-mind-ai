"""The queue. Only a run id goes through Redis, never what the user wrote."""

from typing import Protocol

from taskiq.kicker import AsyncKicker
from taskiq_redis import RedisStreamBroker

QUEUE_NAME = "travelmind"
TASK_NAME = "travelmind.run_plan"
MAX_QUEUE_LENGTH = 1000


class JobQueue(Protocol):
    async def send(self, run_id: str) -> None: ...


def create_broker(redis_url: str, queue_name: str = QUEUE_NAME) -> RedisStreamBroker:
    return RedisStreamBroker(
        redis_url,
        queue_name=queue_name,
        maxlen=MAX_QUEUE_LENGTH,
        # Without a limit, a worker killed while holding this lock would block the others.
        unacknowledged_lock_timeout=60,
    )


class TaskiqQueue:
    def __init__(self, broker: RedisStreamBroker) -> None:
        self._broker = broker

    async def send(self, run_id: str) -> None:
        kicker: AsyncKicker[[str], None] = AsyncKicker(
            task_name=TASK_NAME, broker=self._broker, labels={}
        )
        await kicker.kiq(run_id)
