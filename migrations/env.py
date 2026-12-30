"""Alembic environment: runs migrations over the async database driver."""

import asyncio

from alembic import context
from sqlalchemy import URL, pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from travelmind.config import Settings
from travelmind.db.models import Base


def database_url() -> URL:
    # Tests pass their own URL; otherwise use the application settings.
    url: URL | None = context.config.attributes.get("database_url")
    return url if url is not None else Settings().database_url()


def run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    engine = create_async_engine(database_url(), poolclass=pool.NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(run_migrations)
    await engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("Offline (SQL script) migrations are not supported.")
asyncio.run(run_online())
