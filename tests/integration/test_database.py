"""Needs the local database: docker compose up -d --wait"""

import asyncio
import uuid
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import create_async_engine

from travelmind.config import Settings

VECTOR_INSTALLED = "SELECT count(*) FROM pg_extension WHERE extname = 'vector'"


async def execute(url: URL, sql: str) -> object:
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT", connect_args={"timeout": 5})
    try:
        async with engine.connect() as connection:
            result = await connection.execute(text(sql))
            return result.scalar() if result.returns_rows else None
    finally:
        await engine.dispose()


@pytest.fixture
def empty_database() -> Iterator[URL]:
    """A throwaway database, so tests never touch development data."""
    admin = Settings().database_url()
    name = f"test_{uuid.uuid4().hex}"
    asyncio.run(execute(admin, f'CREATE DATABASE "{name}"'))
    try:
        yield admin.set(database=name)
    finally:
        asyncio.run(execute(admin, f'DROP DATABASE "{name}" WITH (FORCE)'))


def test_migrations_apply_and_revert(empty_database: URL) -> None:
    config = Config("alembic.ini")
    config.attributes["database_url"] = empty_database

    command.upgrade(config, "head")
    assert asyncio.run(execute(empty_database, VECTOR_INSTALLED)) == 1
    distance = "SELECT '[1,0]'::vector <-> '[0,1]'::vector"
    assert asyncio.run(execute(empty_database, distance)) == pytest.approx(2**0.5)

    command.downgrade(config, "base")
    assert asyncio.run(execute(empty_database, VECTOR_INSTALLED)) == 0
