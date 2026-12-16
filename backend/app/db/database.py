import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import URL, text
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings

CONNECT_TIMEOUT_SECONDS = 5


class DatabaseUnavailable(Exception):
    """Safe error for callers that cannot reach PostgreSQL."""


def database_url(settings: Settings) -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=settings.db_user,
        password=settings.db_password.get_secret_value(),
        host=settings.db_host,
        port=settings.db_port,
        database=settings.db_name,
    )


class Database:
    def __init__(self, settings: Settings) -> None:
        self.engine = create_async_engine(
            database_url(settings),
            pool_size=5,
            max_overflow=0,
            pool_timeout=5,
            pool_pre_ping=True,
            hide_parameters=True,
            connect_args={
                "connect_timeout": CONNECT_TIMEOUT_SECONDS,
                "options": "-c statement_timeout=5000",
            },
        )
        self._sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncSession]:
        """Commit on success, roll back on failure and always close the session."""
        try:
            async with self._sessions.begin() as session:
                yield session
        except (OperationalError, PoolTimeout):
            raise DatabaseUnavailable from None

    async def check(self) -> None:
        try:
            async with asyncio.timeout(12), self.engine.connect() as connection:
                result = await connection.scalar(text("SELECT 1"))
        except (DBAPIError, PoolTimeout, TimeoutError):
            raise DatabaseUnavailable from None
        if result != 1:
            raise DatabaseUnavailable

    async def aclose(self) -> None:
        await self.engine.dispose()
