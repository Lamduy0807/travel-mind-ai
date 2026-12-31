"""Accounts and their signed-in sessions."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from travelmind.config import LOCAL_USER
from travelmind.db.models import User, UserSession


@dataclass(frozen=True)
class Account:
    id: uuid.UUID
    email: str
    password_hash: str


class EmailTakenError(Exception):
    pass


class UserStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def create(self, email: str, password_hash: str) -> uuid.UUID:
        """The first account takes over what was made before there was a login."""
        async with self._engine.begin() as db:
            first = await db.scalar(select(func.count()).select_from(User)) == 0
            user_id = LOCAL_USER if first else uuid.uuid4()
            try:
                await db.execute(
                    insert(User).values(id=user_id, email=email, password_hash=password_hash)
                )
            except IntegrityError as error:
                raise EmailTakenError(email) from error
        return user_id

    async def by_email(self, email: str) -> Account | None:
        query = select(User.id, User.email, User.password_hash).where(User.email == email)
        async with self._engine.connect() as db:
            row = (await db.execute(query)).first()
        return Account(*row) if row else None

    async def emails(self) -> list[str]:
        async with self._engine.connect() as db:
            return list(await db.scalars(select(User.email).order_by(User.email)))

    async def set_password(self, user_id: uuid.UUID, password_hash: str) -> None:
        """Also signs the account out everywhere."""
        async with self._engine.begin() as db:
            await db.execute(
                update(User).where(User.id == user_id).values(password_hash=password_hash)
            )
            await db.execute(delete(UserSession).where(UserSession.user_id == user_id))

    async def start_session(
        self, user_id: uuid.UUID, token_hash: str, *, now: datetime, expires_at: datetime
    ) -> None:
        async with self._engine.begin() as db:
            await db.execute(delete(UserSession).where(UserSession.expires_at <= now))
            await db.execute(
                insert(UserSession).values(
                    token_hash=token_hash, user_id=user_id, expires_at=expires_at
                )
            )

    async def signed_in(self, token_hash: str, *, now: datetime) -> tuple[uuid.UUID, str] | None:
        """The user id and email of a session that has not expired."""
        query = (
            select(User.id, User.email)
            .join(UserSession, UserSession.user_id == User.id)
            .where(UserSession.token_hash == token_hash, UserSession.expires_at > now)
        )
        async with self._engine.connect() as db:
            row = (await db.execute(query)).first()
        return (row[0], row[1]) if row else None

    async def end_session(self, token_hash: str) -> None:
        async with self._engine.begin() as db:
            await db.execute(delete(UserSession).where(UserSession.token_hash == token_hash))
