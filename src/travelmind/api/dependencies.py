"""What every endpoint may need. Tests replace these."""

import uuid
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from travelmind.auth import token_hash
from travelmind.db.users import UserStore

VIETNAM = timezone(timedelta(hours=7))
SESSION_COOKIE = "travelmind_session"


def get_users(request: Request) -> UserStore:
    users: UserStore = request.app.state.users
    return users


def get_now() -> datetime:
    return datetime.now(UTC)


async def get_user_id(
    request: Request,
    users: Annotated[UserStore, Depends(get_users)],
    now: Annotated[datetime, Depends(get_now)],
) -> uuid.UUID:
    """Who is signed in. Every endpoint that touches someone's data depends on this."""
    token = request.cookies.get(SESSION_COOKIE)
    found = await users.signed_in(token_hash(token), now=now) if token else None
    if found is None:
        raise HTTPException(401, "sign in first")
    return found[0]


def get_today() -> date:
    return datetime.now(VIETNAM).date()
