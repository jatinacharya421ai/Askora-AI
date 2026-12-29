"""SQLAlchemy metadata, the engine and short per-operation transactions."""

import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, DateTime, MetaData, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

Clock = Callable[[], datetime]
ID_PATTERN = "^[0-9a-f]{24}$"


def utc_now() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    """24 lowercase hex characters: 4 bytes of time, then 8 random bytes."""
    return f"{int(time.time()) & 0xFFFFFFFF:08x}{secrets.token_hex(8)}"


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


def id_check(column: str = "id") -> CheckConstraint:
    return CheckConstraint(f"{column} ~ '{ID_PATTERN}'", name=f"{column}_format")


class CreatedAt:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Timestamps(CreatedAt):
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Database:
    def __init__(self, url: str):
        self.engine = create_async_engine(url, pool_size=5, max_overflow=5, pool_pre_ping=True)
        self._sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncSession]:
        async with self._sessions.begin() as session:
            yield session

    async def ping(self) -> None:
        async with self.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    async def close(self) -> None:
        await self.engine.dispose()


async def retry_id_conflict[T](operation: Callable[[], Awaitable[T]], attempts: int = 3) -> T:
    """Run again with a fresh ID if a generated primary key already exists."""
    for attempt in range(attempts):
        try:
            return await operation()
        except IntegrityError as exc:
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", "") or ""
            if not constraint.startswith("pk_") or attempt == attempts - 1:
                raise
    raise AssertionError("unreachable")


def violates_foreign_key(exc: IntegrityError) -> bool:
    return getattr(exc.orig, "sqlstate", "") == "23503"
