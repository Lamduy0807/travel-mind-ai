import asyncio

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import URL

from tests.integration.conftest import execute

VECTOR_INSTALLED = "SELECT count(*) FROM pg_extension WHERE extname = 'vector'"


def alembic_config(url: URL) -> Config:
    config = Config("alembic.ini")
    config.attributes["database_url"] = url
    return config


def test_migrations_apply_and_revert(empty_database: URL) -> None:
    config = alembic_config(empty_database)

    command.upgrade(config, "head")
    assert asyncio.run(execute(empty_database, VECTOR_INSTALLED)) == 1
    distance = "SELECT '[1,0]'::vector <-> '[0,1]'::vector"
    assert asyncio.run(execute(empty_database, distance)) == pytest.approx(2**0.5)

    command.downgrade(config, "base")
    assert asyncio.run(execute(empty_database, VECTOR_INSTALLED)) == 0


def test_tables_match_the_models(empty_database: URL) -> None:
    config = alembic_config(empty_database)

    command.upgrade(config, "head")

    command.check(config)  # raises if a model changed without a migration
