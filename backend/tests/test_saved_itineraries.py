import asyncio
import os
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, insert, literal, select, text
from sqlalchemy.engine import make_url
from test_manual_images import photo

from app.api.images import itinerary_hash
from app.core.config import Settings
from app.core.event_loop import database_loop_factory
from app.images.manual import ManualImageStore
from app.images.migrate import migrate
from app.images.schemas import GalleryImage, RetrievedImage
from app.itinerary.evaluation_cases import CASES, fixture_itinerary
from app.itinerary.report import ItineraryValidationReport, ValidationMetrics
from app.itinerary.service import GeneratedItinerary, GenerationMetadata, ItineraryGenerationService
from app.itinerary.tables import saved
from app.main import create_app
from app.travel.schemas import TravelRequirementsInput
from app.travel.service import normalize_requirements

PREFIX = "/api/v1/itineraries"
HISTORY = {"X-Itinerary-Key": "test-itinerary-secret"}
INPUT = {"starting_location": " Kyoto ", "destinations": ["Fushimi Inari"], "traveller_count": 2}
PLAN = fixture_itinerary(next(case for case in CASES if case.name == "mandatory-attraction"))


@pytest.fixture
def fake_generation(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []

    async def generate(
        self: ItineraryGenerationService, requirements: TravelRequirementsInput, *, request_id: str
    ) -> GeneratedItinerary:
        calls.append(request_id)
        return GeneratedItinerary(
            request_id=request_id,
            itinerary=(
                fixture_itinerary(next(case for case in CASES if case.name == "ambiguous"))
                if requirements.destinations == ["Springfield"]
                else PLAN
            ),
            normalized_requirements=normalize_requirements(requirements).normalized_requirements,
            generation=GenerationMetadata(
                model=None,
                duration_ms=0,
                provider_attempt_count=1,
                correction_count=0,
                token_usage=None,
                token_usage_complete=False,
            ),
            validation=ItineraryValidationReport(
                internal_consistency="passed",
                request_constraints="passed",
                metrics=ValidationMetrics(requested_destinations=1),
            ),
        )

    monkeypatch.setattr(ItineraryGenerationService, "generate", generate)
    return calls


def test_history_access_and_failed_save(fake_generation: list[str]) -> None:
    from fastapi.testclient import TestClient

    app = create_app(
        Settings(
            environment="development",
            ITINERARY_ACCESS_KEY=HISTORY["X-Itinerary-Key"],
        )
    )
    from app.db.database import DatabaseUnavailable
    from app.itinerary.persistence import SavedItineraries

    async def unavailable(
        self: SavedItineraries, original: object, draft: GeneratedItinerary
    ) -> None:
        raise DatabaseUnavailable

    with (
        pytest.MonkeyPatch.context() as patch,
        TestClient(app, base_url="http://localhost", client=("127.0.0.1", 1234)) as client,
    ):
        patch.setattr(SavedItineraries, "save", unavailable)
        assert client.get(f"{PREFIX}/saved").status_code == 403
        assert client.post(f"{PREFIX}/generate", json=INPUT).status_code == 403
        response = client.post(f"{PREFIX}/generate", json=INPUT, headers=HISTORY)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "database_unavailable"
        blocked = client.post(
            f"{PREFIX}/generate",
            json=INPUT | {"destinations": ["Springfield"]},
            headers=HISTORY,
        )
        assert blocked.status_code == 200
        assert blocked.json()["itinerary_id"] is None
        assert blocked.json()["itinerary"]["planning_status"] == "clarification_required"
    assert len(fake_generation) == 2


def test_saved_itineraries_postgres(
    tmp_path: Path,
    fake_generation: list[str],
) -> None:
    test_url = os.getenv("MANUAL_IMAGES_TEST_URL")
    if not test_url:
        pytest.skip("MANUAL_IMAGES_TEST_URL requires an isolated PostgreSQL test database")
    url = make_url(test_url)
    config = Settings()
    if (
        url.drivername != "postgresql+psycopg"
        or not url.database
        or not url.database.endswith("_test")
        or url.database in {config.db_name, "smart_itinerary"}
    ):
        pytest.fail("An isolated PostgreSQL _test database is required.")
    schema = f"history_test_{uuid4().hex}"
    path = tmp_path / "gallery.sqlite3"
    sqlite = ManualImageStore(str(path))
    destination_id = PLAN.destinations[0].destination_id
    gallery, gallery_key = sqlite.create_gallery(destination_id, itinerary_hash(PLAN))
    image = sqlite.upload(gallery, destination_id, photo())
    gallery_headers = HISTORY | {"X-Gallery-Key": gallery_key}

    engine = create_engine(url, hide_parameters=True)
    try:
        with engine.begin() as connection:
            assert connection.scalar(text("SELECT current_database()")) == url.database
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
            alembic = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
            alembic.attributes["connection"] = connection
            command.upgrade(alembic, "1802_manual_images")
            migrate(path, connection, dry_run=False)
            command.upgrade(alembic, "head")
    finally:
        engine.dispose()

    settings = config.model_copy(
        update={
            "db_host": url.host,
            "db_port": url.port or 5432,
            "db_name": url.database,
            "db_user": url.username,
            "db_password": type(config.db_password)(url.password or ""),
            "environment": "development",
            "host": "127.0.0.1",
            "image_storage_backend": "postgresql",
            "itinerary_access_key": type(config.db_password)(HISTORY["X-Itinerary-Key"]),
        }
    )

    class AutomaticImages:
        available = True
        calls = 0

        async def retrieve_itinerary(
            self, itinerary: object, *, images_per_site: int
        ) -> list[RetrievedImage]:
            self.calls += 1
            picture = GalleryImage.model_validate(
                {
                    "image_url": "https://upload.wikimedia.org/test.jpg",
                    "license_name": "CC BY",
                    "author": "Photographer",
                }
            )
            if self.available:
                return [
                    RetrievedImage.model_validate(
                        picture.model_dump()
                        | {
                            "destination_id": destination_id,
                            "status": "found",
                            "gallery": [picture],
                        }
                    )
                ]
            return [RetrievedImage(destination_id=destination_id, status="unavailable")]

    async def exercise() -> None:
        app = create_app(settings)
        automatic = AutomaticImages()
        transport = httpx.ASGITransport(app=app)
        async with app.router.lifespan_context(app):
            app.state.database.engine.update_execution_options(schema_translate_map={None: schema})
            app.state.image_service = automatic
            async with httpx.AsyncClient(
                transport=transport, base_url="http://localhost"
            ) as client:
                first = await client.post(f"{PREFIX}/generate", headers=HISTORY, json=INPUT)
                second = await client.post(f"{PREFIX}/generate", headers=HISTORY, json=INPUT)
                assert first.status_code == second.status_code == 200
                itinerary_id = first.json()["itinerary_id"]
                other = second.json()["itinerary_id"]
                url = f"{PREFIX}/saved/{itinerary_id}"
                assert itinerary_id != other

                page = await client.get(f"{PREFIX}/saved?limit=1", headers=HISTORY)
                assert page.json()["items"][0]["itinerary_id"] == other
                assert "draft" not in page.json()["items"][0]
                assert page.json()["next_offset"] == 1
                next_page = await client.get(f"{PREFIX}/saved?limit=1&offset=1", headers=HISTORY)
                assert next_page.json()["items"][0]["itinerary_id"] == itinerary_id
                assert (await client.get(url)).status_code == 403
                assert (await client.delete(url)).status_code == 403
                before = (await client.get(url, headers=HISTORY)).json()
                assert before["original_requirements"] == INPUT
                assert before["draft"] == first.json()
                assert len(fake_generation) == 2 and automatic.calls == 0

                payload = {"gallery_id": gallery}
                endpoint = f"{url}/galleries"
                assert (
                    await client.post(endpoint, json=payload, headers=HISTORY)
                ).status_code == 404
                response = await client.post(endpoint, json=payload, headers=gallery_headers)
                assert response.status_code == 204
                response = await client.post(
                    f"{PREFIX}/saved/{other}/galleries", json=payload, headers=gallery_headers
                )
                assert response.status_code == 409

                body = {"itinerary": first.json()["itinerary"]}
                params = {"itinerary_id": itinerary_id, "gallery_id": gallery}
                response = await client.post(
                    f"{PREFIX}/images", params=params, json=body, headers=gallery_headers
                )
                assert response.status_code == 200, response.text
                assert len(response.json()["images"][0]["gallery"]) == 2
                params["itinerary_id"] = other
                response = await client.post(
                    f"{PREFIX}/images", params=params, json=body, headers=gallery_headers
                )
                assert response.status_code == 404
                automatic.available = False
                await client.post(
                    f"{PREFIX}/images",
                    params={"itinerary_id": itinerary_id},
                    json=body,
                    headers=HISTORY,
                )
                record = (await client.get(url, headers=HISTORY)).json()
                assert record["automatic_images"][destination_id]["license_name"] == "CC BY"
                assert record["manual_gallery_ids"] == {destination_id: gallery}
                assert automatic.calls == 2

                with pytest.raises(RuntimeError, match="rollback"):
                    async with app.state.database.transaction() as session:
                        await session.execute(
                            insert(saved).from_select(
                                [
                                    "itinerary_id",
                                    "owner_hash",
                                    "trip_title",
                                    "prompt_version",
                                    "original_requirements",
                                    "snapshot",
                                ],
                                select(
                                    literal(uuid4()),
                                    saved.c.owner_hash,
                                    saved.c.trip_title,
                                    saved.c.prompt_version,
                                    saved.c.original_requirements,
                                    saved.c.snapshot,
                                ).limit(1),
                            )
                        )
                        raise RuntimeError("rollback")
                assert (
                    len((await client.get(f"{PREFIX}/saved", headers=HISTORY)).json()["items"]) == 2
                )

        restarted = create_app(settings)
        async with restarted.router.lifespan_context(restarted):
            restarted.state.database.engine.update_execution_options(
                schema_translate_map={None: schema}
            )
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=restarted), base_url="http://localhost"
            ) as client:
                assert (await client.get(url, headers=HISTORY)).json() == record
                assert (await client.delete(url, headers=HISTORY)).status_code == 204
                assert (await client.get(url, headers=HISTORY)).status_code == 404
                assert (
                    await client.get(f"{PREFIX}/saved/{other}", headers=HISTORY)
                ).status_code == 200
                for variant, thumbnail in (("file", False), ("thumbnail", True)):
                    response = await client.get(
                        f"{PREFIX}/images/manual/{gallery}/{image}/{variant}",
                        headers=gallery_headers,
                    )
                    original = sqlite.get(gallery, image, thumbnail)
                    assert original is not None
                    assert response.content == original[0]

    asyncio.run(exercise(), loop_factory=database_loop_factory())


def test_swagger_keeps_gallery_and_itinerary_keys_distinct() -> None:
    schema = create_app(Settings(_env_file=None)).openapi()
    schemes = schema["components"]["securitySchemes"]
    assert schemes["ItineraryKey"]["name"] == "X-Itinerary-Key"
    assert schemes["GalleryKey"]["name"] == "X-Gallery-Key"
    paths = schema["paths"]
    operation = paths[f"{PREFIX}/saved/{{itinerary_id}}/galleries"]["post"]
    assert {name for requirement in operation["security"] for name in requirement} == {
        "ItineraryKey",
        "GalleryKey",
    }
    assert paths[f"{PREFIX}/generate"]["post"]["security"] == [{"ItineraryKey": []}]
