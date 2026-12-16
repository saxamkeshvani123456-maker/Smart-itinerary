import asyncio
import os
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.core.event_loop import database_loop_factory
from app.db.database import Database, database_url
from app.db.diagnose import diagnose
from app.main import create_app


def test_postgres_settings_preserve_password_and_redact_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    password = " p@ss:/?#%+ "
    dotenv = tmp_path / ".env"
    dotenv.write_text(f'DB_PASSWORD="{password}"\nDB_PORT=5433\n', encoding="utf-8")
    monkeypatch.delenv("DB_PASSWORD", raising=False)
    monkeypatch.setenv("DB_PORT", "5434")
    settings = Settings(_env_file=dotenv)
    url = database_url(settings)
    assert url.port == 5434
    assert url.password == password
    assert make_url(url.render_as_string(hide_password=False)).password == password
    assert password not in repr(settings) + str(url)
    assert "db_password" not in settings.model_dump()


def test_postgres_port_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DB_PORT", "65536")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_postgres_lifespan_is_lazy_and_disposes_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    closed: list[Database] = []
    close = Database.aclose

    async def track_close(database: Database) -> None:
        closed.append(database)
        await close(database)

    async def unexpected_connect(*args: Any, **kwargs: Any) -> None:
        pytest.fail("Startup and liveness must not connect to PostgreSQL")

    monkeypatch.setattr(Database, "aclose", track_close)
    monkeypatch.setattr(psycopg.AsyncConnection, "connect", unexpected_connect)
    app = create_app(Settings(_env_file=None, environment="test"))
    with TestClient(app) as client:
        database = app.state.database
        assert client.get("/health").status_code == 200
        pool = database.engine.pool
    assert closed == [database]
    assert database.engine.pool is not pool


@pytest.mark.parametrize("reason", ["authentication failed", "connection refused"])
def test_postgres_failures_are_sanitized(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], reason: str
) -> None:
    private = "private-example-password"

    async def refuse(*args: Any, **kwargs: Any) -> None:
        raise psycopg.OperationalError(f"{reason}: {private}")

    monkeypatch.setattr(psycopg.AsyncConnection, "connect", refuse)
    settings = Settings(_env_file=None, environment="test", DB_PASSWORD=private)
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/v1/status/database")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "database_unavailable"
        assert response.json()["request_id"] == response.headers["x-request-id"]
        assert private not in response.text
        assert client.get("/health").status_code == 200
    assert asyncio.run(diagnose(settings)) == 1
    output = capsys.readouterr()
    assert "unavailable" in output.out
    assert private not in output.out + output.err


def test_postgres_status_success(monkeypatch: pytest.MonkeyPatch) -> None:
    async def connected(self: Database) -> None:
        return None

    monkeypatch.setattr(Database, "check", connected)
    with TestClient(create_app(Settings(_env_file=None, environment="test"))) as client:
        response = client.get("/api/v1/status/database")
        assert response.status_code == 200
        assert response.json() == {"status": "connected"}


def test_postgres_integration() -> None:
    from sqlalchemy import text

    test_name = os.getenv("DB_TEST_NAME")
    if not test_name:
        pytest.skip("Set DB_TEST_NAME to an explicitly provisioned PostgreSQL test database")
    settings = Settings()
    if not test_name.endswith("_test") or test_name == settings.db_name:
        pytest.fail("DB_TEST_NAME must end in _test and differ from DB_NAME")
    settings = settings.model_copy(update={"db_name": test_name})

    async def verify() -> None:
        database = Database(settings)
        try:
            await database.check()
            async with database.transaction() as session:
                assert await session.scalar(text("SELECT current_database()")) == test_name
            assert session.get_transaction() is None
            with pytest.raises(RuntimeError, match="roll back"):
                async with database.transaction() as session:
                    assert await session.scalar(text("SELECT 1")) == 1
                    raise RuntimeError("roll back")
            assert session.get_transaction() is None
        finally:
            await database.aclose()

    asyncio.run(verify(), loop_factory=database_loop_factory())
