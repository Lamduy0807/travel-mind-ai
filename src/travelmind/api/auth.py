"""Signing in and out. Accounts are made with scripts/user.py; there is no open sign-up."""

import asyncio
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from travelmind.api.dependencies import SESSION_COOKIE, get_now, get_users
from travelmind.api.guard import get_records
from travelmind.auth import (
    MAX_PASSWORD_CHARS,
    SESSION_LIFETIME,
    new_token,
    normalise_email,
    password_matches,
    token_hash,
)
from travelmind.db.records import Records
from travelmind.db.users import UserStore

MAX_FAILURES = 5
# Across all emails from one address, against trying one password on many accounts.
MAX_FAILURES_PER_CLIENT = 20
FAILURE_WINDOW = timedelta(minutes=15)

router = APIRouter(prefix="/api/v1/auth")


class LoginThrottle:
    """Slows down password guessing. Kept in memory, which is enough for one API process."""

    def __init__(self) -> None:
        self._failures: dict[str, list[datetime]] = {}

    def attempt(self, key: str, now: datetime, limit: int = MAX_FAILURES) -> None:
        """Counts an attempt before the password is checked, so parallel guesses count too."""
        self._failures = {
            key: recent
            for key, times in self._failures.items()
            if (recent := [t for t in times if now - t < FAILURE_WINDOW])
        }
        if len(self._failures.get(key, [])) >= limit:
            raise HTTPException(429, "too many attempts; wait 15 minutes")
        self._failures.setdefault(key, []).append(now)

    def passed(self, email: str, client: str) -> None:
        self._failures.pop(email, None)
        if self._failures.get(client):
            self._failures[client].pop()  # this attempt was not a failure


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_CHARS)


class Me(BaseModel):
    email: str


Users = Annotated[UserStore, Depends(get_users)]
Now = Annotated[datetime, Depends(get_now)]
Log = Annotated[Records, Depends(get_records)]


@router.post("/login", response_model=Me)
async def login(
    body: Login, request: Request, response: Response, users: Users, now: Now, log: Log
) -> Me:
    email = normalise_email(body.email)
    throttle: LoginThrottle = request.app.state.throttle
    client = f"client {request.client.host if request.client else 'unknown'}"  # never an email
    try:
        throttle.attempt(client, now, MAX_FAILURES_PER_CLIENT)
        throttle.attempt(email, now)
    except HTTPException:
        await log.log("login_blocked")
        raise
    account = await users.by_email(email)
    stored = account.password_hash if account else None
    # Hashing is slow on purpose, so it runs outside the event loop.
    matches = await asyncio.to_thread(password_matches, body.password, stored)
    if not matches or account is None:
        await log.log("login_failed", account.id if account else None)
        # The same answer for an unknown email, so that accounts cannot be discovered.
        raise HTTPException(401, "wrong email or password")
    throttle.passed(email, client)
    token = new_token()
    await users.start_session(
        account.id, token_hash(token), now=now, expires_at=now + SESSION_LIFETIME
    )
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        httponly=True,  # page scripts cannot read it
        samesite="strict",
        secure=request.url.scheme == "https",
    )
    await log.log("login", account.id)
    return Me(email=account.email)


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response, users: Users, now: Now, log: Log) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        found = await users.signed_in(token_hash(token), now=now)
        await users.end_session(token_hash(token))
        if found:
            await log.log("logout", found[0])
    response.delete_cookie(SESSION_COOKIE)


@router.get("/me", response_model=Me)
async def me(request: Request, users: Users, now: Now) -> Me:
    token = request.cookies.get(SESSION_COOKIE)
    found = await users.signed_in(token_hash(token), now=now) if token else None
    if found is None:
        raise HTTPException(401, "sign in first")
    return Me(email=found[1])
