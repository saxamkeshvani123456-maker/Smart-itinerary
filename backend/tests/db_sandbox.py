"""Guarded PostgreSQL sandbox shared by regression tests and the local benchmark."""

import os
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import URL, Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from app.core.config import Settings
from app.db.database import Database
from app.images.tables import verification


class UnsafeTestDatabase(ValueError):
    pass


def checked_url(value: str, development_name: str) -> URL:
    try:
        url = make_url(value)
    except (ArgumentError, ValueError):
        raise UnsafeTestDatabase("Invalid test database URL.") from None
    if (
        url.drivername != "postgresql+psycopg"
        or url.host not in {"127.0.0.1", "::1", "localhost"}
        or not url.username
        or not url.database
        or not url.database.endswith("_test")
        or url.database.casefold() in {development_name.casefold(), "smart_itinerary"}
        or url.query
    ):
        raise UnsafeTestDatabase(
            "A separate loopback PostgreSQL database ending in _test is required."
        )
    return url


@dataclass(frozen=True)
class Sandbox:
    engine: Engine
    settings: Settings
    schema: str

    @contextmanager
    def connection(self) -> Iterator[Connection]:
        with self.engine.begin() as connection:
            connection.execute(text(f'SET LOCAL search_path TO "{self.schema}"'))
            yield connection

    def upgrade(self, revision: str = "head") -> None:
        with self.connection() as connection:
            config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
            config.attributes["connection"] = connection
            command.upgrade(config, revision)

    def enable_images(self) -> None:
        with self.connection() as connection:
            connection.execute(verification.insert().values(id=1, gallery_count=0, image_count=0))

    @asynccontextmanager
    async def database(self) -> AsyncIterator[Database]:
        database = Database(self.settings)
        database.engine.update_execution_options(schema_translate_map={None: self.schema})
        try:
            yield database
        finally:
            await database.aclose()


@contextmanager
def sandbox(value: str) -> Iterator[Sandbox]:
    url = checked_url(value, Settings().db_name)
    assert url.database is not None
    settings = Settings(
        _env_file=None,
        DB_HOST=url.host or "",
        DB_PORT=url.port or 5432,
        DB_NAME=url.database,
        DB_USER=url.username or "",
        DB_PASSWORD=SecretStr(url.password or ""),
        APP_ENVIRONMENT="test",
    )
    engine = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 5})
    schema = f"db_regression_{uuid4().hex}"
    try:
        with engine.begin() as connection:
            if connection.scalar(text("SELECT current_database()")) != settings.db_name:
                raise UnsafeTestDatabase(
                    "Server database does not match the dedicated test database."
                )
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        try:
            yield Sandbox(engine, settings, schema)
        finally:
            with engine.begin() as connection:
                if connection.scalar(text("SELECT current_database()")) != settings.db_name:
                    raise UnsafeTestDatabase("Cleanup database does not match the test database.")
                connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    finally:
        engine.dispose()


def configured_url() -> str | None:
    return os.getenv("MANUAL_IMAGES_TEST_URL")
