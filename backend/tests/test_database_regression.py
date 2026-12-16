import asyncio
import logging
from contextlib import AsyncExitStack
from uuid import UUID, uuid4

import httpx
import pytest
from db_sandbox import Sandbox, UnsafeTestDatabase, checked_url
from db_workload import draft
from fastapi import HTTPException
from sqlalchemy import event, func, insert, select, text
from sqlalchemy.exc import IntegrityError
from test_manual_images import photo

from app.core.config import Settings
from app.core.event_loop import database_loop_factory
from app.db.database import DatabaseUnavailable
from app.images.postgres import PostgresImageStore
from app.images.schemas import GalleryImage, RetrievedImage
from app.images.tables import galleries, images
from app.itinerary.persistence import SavedItineraries
from app.itinerary.tables import links, saved
from app.main import create_app

PREFIX = "/api/v1/itineraries/saved"


@pytest.fixture
def isolated(database_sandbox: Sandbox) -> Sandbox:
    database_sandbox.upgrade()
    database_sandbox.enable_images()
    return database_sandbox


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://localhost/smart_itinerary",
        "postgresql+psycopg://localhost/development_test",
        "postgresql+psycopg://remote.example/smart_itinerary_test",
        "postgresql+psycopg://localhost/isolated_test?dbname=smart_itinerary",
        "not-a-url",
    ],
)
def test_sandbox_rejects_unsafe_database_urls(url: str) -> None:
    with pytest.raises(UnsafeTestDatabase):
        checked_url(url, "development_test")


def test_fresh_schema_constraints_and_rollback(isolated: Sandbox) -> None:
    with isolated.connection() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == (
            "1803_saved_itineraries"
        )
    with pytest.raises(IntegrityError) as bad_association:
        with isolated.connection() as connection:
            connection.execute(
                insert(galleries).values(
                    gallery_id=str(uuid4()),
                    destination_id="dest-1",
                    itinerary_hash="x",
                    token_hash="x",
                )
            )
            connection.execute(
                insert(links).values(
                    itinerary_id=uuid4(),
                    destination_id="dest-1",
                    gallery_id=str(uuid4()),
                )
            )
    assert getattr(bad_association.value.orig, "sqlstate", None) == "23503"

    async def exercise() -> None:
        async with isolated.database() as database:
            store = PostgresImageStore(database)
            gallery, _ = await store.create_gallery("dest-1", "fingerprint")
            with isolated.connection() as connection:
                assert connection.scalar(select(func.count()).select_from(galleries)) == 1
                with connection.begin_nested():
                    connection.execute(
                        text(
                            "ALTER TABLE manual_images ADD CONSTRAINT synthetic_refuse_upload "
                            "CHECK (file_size = 0)"
                        )
                    )
            with pytest.raises(DatabaseUnavailable):
                await store.upload(gallery, "dest-1", photo())
            assert await store.list(gallery, "http://localhost/photos/") == []
            with isolated.connection() as connection:
                connection.execute(
                    text("ALTER TABLE manual_images DROP CONSTRAINT synthetic_refuse_upload")
                )
            image_id = await store.upload(gallery, "dest-1", photo())
            assert await store.get(gallery, image_id, False)
            # Check the composite FK prohibits an image from changing its destination.
            with pytest.raises(IntegrityError) as mismatch:
                with isolated.connection() as connection:
                    connection.execute(images.update().values(destination_id="wrong"))
            assert getattr(mismatch.value.orig, "sqlstate", None) == "23503"

    asyncio.run(exercise(), loop_factory=database_loop_factory())


def test_concurrent_history_and_gallery_writes(isolated: Sandbox) -> None:
    async def exercise() -> None:
        async with isolated.database() as database:
            trip = draft()
            store = SavedItineraries(database, "one")
            outsider = SavedItineraries(database, "two")
            injection = "x'); DROP TABLE saved_itineraries; --"
            ids = await asyncio.gather(*(store.save({"text": injection}, trip) for _ in range(12)))
            assert len(set(ids)) == 12
            rows = await asyncio.gather(*(store.get(key) for key in ids))
            assert all(row.original_requirements == {"text": injection} for row in rows)
            assert all(row.draft.itinerary == trip.itinerary for row in rows)
            assert all(row.created_at.utcoffset() is not None for row in rows)
            assert all(row.created_at == row.modified_at for row in rows)
            assert (await outsider.page(50, 0)).items == []

            statements: list[str] = []

            def capture(*args: object) -> None:
                statements.append(str(args[2]))

            event.listen(database.engine.sync_engine, "before_cursor_execute", capture)
            try:
                assert len((await store.page(5, 0)).items) == 5
                list_queries = statements.copy()
                statements.clear()
                await store.get(ids[0])
                assert len(statements) == 1
            finally:
                event.remove(database.engine.sync_engine, "before_cursor_execute", capture)
            query = next(query for query in list_queries if "saved_itineraries" in query)
            assert all(
                name not in query
                for name in (
                    "snapshot",
                    "original_requirements",
                    "automatic_images",
                    "manual_images",
                    "thumbnail",
                )
            )

            destination = trip.itinerary.destinations[0].destination_id

            async def remember(index: int) -> None:
                picture = GalleryImage.model_validate(
                    {
                        "image_url": f"https://upload.wikimedia.org/fixture-{index}.jpg",
                        "license_name": "CC BY",
                    }
                )
                result = RetrievedImage.model_validate(
                    picture.model_dump()
                    | {
                        "destination_id": destination,
                        "status": "found",
                        "gallery": [picture],
                    }
                )
                await store.remember_images(ids[0], trip.itinerary, [result])

            await asyncio.gather(*(remember(i) for i in range(8)))
            result = await store.get(ids[0])
            assert len(result.automatic_images[destination].gallery) == 8
            assert result.modified_at >= result.created_at
            for operation in (outsider.get(ids[0]), outsider.delete(ids[0])):
                with pytest.raises(HTTPException) as absent:
                    await operation
                assert absent.value.status_code == 404

            image_store = PostgresImageStore(database)
            gallery_id, key = await image_store.create_gallery(destination, "fingerprint")

            async def link(itinerary_id: UUID) -> tuple[UUID, int]:
                try:
                    await store.associate(itinerary_id, destination, UUID(gallery_id))
                except HTTPException as error:
                    return itinerary_id, error.status_code
                return itinerary_id, 204

            associations = await asyncio.gather(link(ids[0]), link(ids[1]))
            assert sorted(status for _, status in associations) == [204, 409]
            winner = next(key for key, status in associations if status == 204)

            # Hold an uncommitted deletion while a reader sees the prior consistent snapshot.
            async with database.transaction() as session:
                await session.execute(saved.delete().where(saved.c.itinerary_id == winner))
                visible = await store.get(winner)
                assert visible.manual_gallery_ids == {destination: UUID(gallery_id)}
            with pytest.raises(HTTPException) as deleted:
                await store.get(winner)
            assert deleted.value.status_code == 404
            assert await image_store.authorize(gallery_id, key) == (destination, "fingerprint")

    asyncio.run(exercise(), loop_factory=database_loop_factory())


def test_timeout_cancellation_and_pool_recovery(isolated: Sandbox) -> None:
    async def exercise() -> None:
        async with isolated.database() as database:
            with pytest.raises(DatabaseUnavailable):
                async with database.transaction() as session:
                    await session.execute(text("SET LOCAL statement_timeout = '30ms'"))
                    await session.execute(text("SELECT pg_sleep(2)"))

            pid: asyncio.Future[int] = asyncio.get_running_loop().create_future()

            async def write_then_wait() -> None:
                async with database.transaction() as session:
                    await session.execute(
                        galleries.insert().values(
                            gallery_id=str(uuid4()),
                            destination_id="cancelled",
                            itinerary_hash="x",
                            token_hash="y",
                        )
                    )
                    backend = await session.scalar(text("SELECT pg_backend_pid()"))
                    assert backend is not None
                    pid.set_result(int(backend))
                    await session.execute(text("SELECT pg_sleep(30)"))

            task = asyncio.create_task(write_then_wait())
            try:
                async with asyncio.timeout(4), database.engine.connect() as observer:
                    backend = await pid
                    while not await observer.scalar(
                        text(
                            "SELECT wait_event = 'PgSleep' FROM pg_stat_activity WHERE pid = :pid"
                        ),
                        {"pid": backend},
                    ):
                        await asyncio.sleep(0.01)
                        await observer.rollback()  # Refresh the statistics snapshot.
            finally:
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            async with database.transaction() as session:
                assert await session.scalar(select(func.count()).select_from(galleries)) == 0

            await database.engine.dispose()  # Ensure the next checkout sees this single socket.
            async with database.engine.connect() as connection:
                stale = await connection.scalar(text("SELECT pg_backend_pid()"))
            with isolated.connection() as admin:
                assert admin.scalar(text("SELECT pg_terminate_backend(:pid)"), {"pid": stale})
            await database.check()

            async with AsyncExitStack() as stack:
                for _ in range(5):
                    await stack.enter_async_context(database.engine.connect())
                with pytest.raises(DatabaseUnavailable):
                    await database.check()
            await database.check()

    asyncio.run(exercise(), loop_factory=database_loop_factory())


def test_history_loopback_and_wrong_key_do_not_log_secrets(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="smart_itinerary")
    private = "fixture-key-never-log"
    wrong = "wrong-fixture-key"
    app = create_app(
        Settings(
            _env_file=None,
            APP_ENVIRONMENT="development",
            APP_HOST="127.0.0.1",
            ITINERARY_ACCESS_KEY=private,
        )
    )

    async def exercise() -> None:
        for address, headers, status in [
            ("127.0.0.1", {"X-Itinerary-Key": wrong}, 403),
            ("127.0.0.1", {"X-Itinerary-Key": private, "X-Forwarded-For": "127.0.0.1"}, 404),
            ("192.0.2.4", {"X-Itinerary-Key": private}, 404),
        ]:
            transport = httpx.ASGITransport(app=app, client=(address, 1000))
            async with httpx.AsyncClient(
                transport=transport, base_url="http://localhost"
            ) as client:
                result = await client.get(PREFIX, headers=headers)
                assert result.status_code == status
                assert private not in result.text and wrong not in result.text
        assert private not in caplog.text and wrong not in caplog.text

    asyncio.run(exercise())
