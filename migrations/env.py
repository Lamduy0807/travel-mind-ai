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


def include_name(name: str | None, kind: str, parents: object) -> bool:
    # LangGraph creates and upgrades its own checkpoint tables; Alembic must leave them alone.
    return not (kind == "table" and (name or "").startswith("checkpoint"))


def run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection, target_metadata=Base.metadata, include_name=include_name
    )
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
