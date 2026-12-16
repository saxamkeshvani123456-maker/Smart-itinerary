import asyncio
from pathlib import Path
from uuid import uuid4

import pytest
from db_sandbox import Sandbox
from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from test_manual_images import photo

from app.core.config import Settings
from app.core.event_loop import database_loop_factory
from app.db.database import Database, DatabaseUnavailable
from app.images.manual import ManualImageStore
from app.images.migrate import MigrationError, migrate
from app.images.postgres import PostgresImageStore
from app.images.tables import galleries, images, verification


def test_manual_image_migration_and_postgres_storage(
    tmp_path: Path, database_sandbox: Sandbox
) -> None:
    source = tmp_path / "sqlite-backup.sqlite3"
    sqlite = ManualImageStore(str(source))
    gallery, key = sqlite.create_gallery("dest-1", "a" * 64)
    other, _ = sqlite.create_gallery("dest-1", "b" * 64)
    image_id = sqlite.upload(gallery, "dest-1", photo())
    source_bytes = source.read_bytes()

    isolated = database_sandbox
    isolated.upgrade()

    def run_migration(*, dry_run: bool = False) -> dict[str, int | bool]:
        with isolated.connection() as connection:
            return migrate(source, connection, dry_run=dry_run)

    assert run_migration(dry_run=True)["images_to_insert"] == 1

    # An unrelated target row forces the transfer to abort. Its own inserts roll back.
    with isolated.connection() as connection:
        assert connection.scalar(select(func.count()).select_from(galleries)) == 0
        connection.execute(
            galleries.insert().values(
                gallery_id=str(uuid4()),
                destination_id="unrelated",
                itinerary_hash="x" * 64,
                token_hash="y" * 64,
            )
        )
    with pytest.raises(MigrationError, match="outside the SQLite source"):
        run_migration()
    with isolated.connection() as connection:
        assert connection.scalar(select(func.count()).select_from(galleries)) == 1
        assert connection.scalar(select(verification.c.id)) is None
        connection.execute(delete(galleries).where(galleries.c.destination_id == "unrelated"))

    async def verify_storage() -> None:
        database = Database(isolated.settings)
        database.engine.update_execution_options(schema_translate_map={None: isolated.schema})
        store = PostgresImageStore(database)
        try:
            with pytest.raises(DatabaseUnavailable):
                await store.authorize(gallery, key)
            assert run_migration()["images_inserted"] == 1
            assert run_migration()["images_inserted"] == 0

            assert await store.authorize(gallery, key) == ("dest-1", "a" * 64)
            with pytest.raises(HTTPException) as exc:
                await store.authorize(other, key)
            assert exc.value.status_code == 404
            for thumbnail in (False, True):
                assert await store.get(gallery, image_id, thumbnail) == sqlite.get(
                    gallery, image_id, thumbnail
                )
            assert await store.get(other, image_id, False) is None
            assert not await store.delete(other, image_id)
            assert len(await store.list(gallery, "http://localhost/images/")) == 1
            with isolated.connection() as connection:
                connection.execute(
                    update(images).where(images.c.image_id == image_id).values(thumbnail=b"changed")
                )
            with pytest.raises(MigrationError, match="checksum"):
                run_migration()
            assert await store.delete(gallery, image_id)
            assert await store.get(gallery, image_id, False) is None
            with pytest.raises(MigrationError, match="missing"):
                run_migration()

            async def upload() -> bool:
                try:
                    await store.upload(gallery, "dest-1", photo())
                except HTTPException as error:
                    assert error.status_code == 409
                    return False
                return True

            assert sum(await asyncio.gather(*(upload() for _ in range(12)))) == 8
            assert len(await store.list(gallery, "http://localhost/images/")) == 8
        finally:
            await database.aclose()

    asyncio.run(verify_storage(), loop_factory=database_loop_factory())
    assert source.read_bytes() == source_bytes


def test_postgres_mode_does_not_fall_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    async def unavailable(self: PostgresImageStore, gallery_id: str, token: str) -> tuple[str, str]:
        raise DatabaseUnavailable

    monkeypatch.setattr(PostgresImageStore, "authorize", unavailable)
    sqlite_path = tmp_path / "never-open.sqlite3"
    app = create_app(
        Settings(
            environment="development",
            IMAGE_STORAGE_BACKEND="postgresql",
            IMAGE_DATABASE_PATH=str(sqlite_path),
        )
    )
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 1234)) as client:
        response = client.get(f"/api/v1/itineraries/images/manual/{uuid4()}/{uuid4()}/file")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "database_unavailable"
    assert not sqlite_path.exists()
