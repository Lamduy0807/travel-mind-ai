"""Shows the latest entries of the audit log: who did what, by id.

uv run python scripts/audit.py
"""

from sqlalchemy.ext.asyncio import create_async_engine

from travelmind.config import Settings
from travelmind.db.records import Records
from travelmind.runtime import run


async def main() -> None:
    engine = create_async_engine(Settings().database_url())
    try:
        for event in reversed(await Records(engine).recent()):
            print(f"{event.at:%Y-%m-%d %H:%M:%S}Z  {event.user_id or '-'}  {event.action}", end="")
            print(f"  {event.subject}" if event.subject else "")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    run(main())
