import io
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.core.config import Settings
from app.images.manual import MAX_UPLOAD_BYTES
from app.images.schemas import GalleryImage, RetrievedImage
from app.itinerary.evaluation_cases import CASES, fixture_itinerary
from app.itinerary.schemas import ItineraryResult
from app.main import create_app

PREFIX = "/api/v1/itineraries/images"


@pytest.fixture
def draft() -> dict[str, object]:
    return dict(
        json.loads(
            fixture_itinerary(
                next(case for case in CASES if case.name == "mandatory-attraction")
            ).model_dump_json()
        )
    )


def gallery(client: TestClient, draft: dict[str, object]) -> tuple[str, dict[str, str]]:
    response = client.post(
        f"{PREFIX}/manual/galleries", json={"itinerary": draft, "destination_id": "dest-1"}
    )
    assert response.status_code == 201, response.text
    data = response.json()
    return str(data["gallery_id"]), {"X-Gallery-Key": data["access_key"]}


def photo(format_name: str = "PNG", size: tuple[int, int] = (20, 10)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size).save(buffer, format_name)
    return buffer.getvalue()


def test_manual_storage_restart_and_access(tmp_path: Path, draft: dict[str, object]) -> None:
    path = tmp_path / "images.sqlite3"
    settings = Settings(
        IMAGE_DATABASE_PATH=str(path), IMAGE_STORAGE_BACKEND="sqlite", environment="development"
    )
    with TestClient(
        create_app(settings), base_url="http://localhost", client=("127.0.0.1", 1234)
    ) as client:
        identifier, key = gallery(client, draft)
        other, other_key = gallery(client, draft)
        response = client.post(
            f"{PREFIX}/manual/{identifier}",
            headers=key,
            files={"photograph": ("input.png", photo(size=(2400, 1200)), "image/png")},
        )
        assert response.status_code == 201, response.text
        image_id = response.json()["image_id"]
    assert list(tmp_path.iterdir()) == [path]
    with closing(sqlite3.connect(path)) as db:
        row = db.execute(
            "SELECT typeof(image), typeof(thumbnail), width, height FROM manual_images"
        ).fetchone()
        assert row == ("blob", "blob", 1920, 960)

    with TestClient(
        create_app(settings), base_url="http://localhost", client=("127.0.0.1", 1234)
    ) as client:
        url = f"{PREFIX}/manual/{identifier}/{image_id}"
        assert client.get(f"{url}/file").status_code == 404
        assert (
            client.get(f"{PREFIX}/manual/{other}/{image_id}/file", headers=other_key).status_code
            == 404
        )
        assert client.delete(url, headers=other_key).status_code == 404
        for variant, size in [("file", (1920, 960)), ("thumbnail", (480, 240))]:
            response = client.get(f"{url}/{variant}", headers=key)
            assert response.status_code == 200
            assert response.headers["content-type"] == "image/jpeg"
            with Image.open(io.BytesIO(response.content)) as image:
                assert image.size == size
        assert client.delete(url, headers=key).status_code == 204
        assert client.get(f"{url}/file", headers=key).status_code == 404


def test_upload_rejections_and_limit(tmp_path: Path, draft: dict[str, object]) -> None:
    settings = Settings(
        IMAGE_DATABASE_PATH=str(tmp_path / "images.sqlite3"),
        IMAGE_STORAGE_BACKEND="sqlite",
        environment="development",
    )
    with TestClient(
        create_app(settings), base_url="http://localhost", client=("127.0.0.1", 1234)
    ) as client:
        identifier, key = gallery(client, draft)
        url = f"{PREFIX}/manual/{identifier}"
        for content, status in [
            (b"corrupt", 422),
            (photo("GIF"), 415),
            (b"x" * (MAX_UPLOAD_BYTES + 1), 413),
            (b"x" * (MAX_UPLOAD_BYTES + 100_000), 413),
        ]:
            response = client.post(url, headers=key, files={"photograph": ("test.png", content)})
            assert response.status_code == status, response.text
        raw = photo("WEBP")
        for index in range(9):
            response = client.post(url, headers=key, files={"photograph": ("test.webp", raw)})
            assert response.status_code == (201 if index < 8 else 409)


def test_composition_and_production_gate(tmp_path: Path, draft: dict[str, object]) -> None:
    class AutomaticImages:
        async def retrieve_itinerary(
            self, itinerary: ItineraryResult, *, images_per_site: int
        ) -> list[RetrievedImage]:
            return [
                RetrievedImage(
                    destination_id=itinerary.destinations[0].destination_id,
                    status="found",
                    image_title="Automatic cover",
                    gallery=[GalleryImage(license_name="CC BY")],
                )
            ]

    app = create_app(
        Settings(
            IMAGE_DATABASE_PATH=str(tmp_path / "images.sqlite3"),
            IMAGE_STORAGE_BACKEND="sqlite",
            environment="development",
        )
    )
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 1234)) as client:
        app.state.image_service = AutomaticImages()
        identifier, key = gallery(client, draft)
        upload = client.post(
            f"{PREFIX}/manual/{identifier}",
            headers=key,
            files={"photograph": ("test.jpg", photo("JPEG"))},
        )
        assert upload.status_code == 201
        result = client.post(
            PREFIX, params={"gallery_id": identifier}, headers=key, json={"itinerary": draft}
        )
        data = result.json()["images"][0]
        assert data["image_title"] == "Automatic cover"
        assert [item["source"] for item in data["gallery"]] == ["automatic", "manual"]
        assert data["gallery"][0]["license_name"] == "CC BY"
        assert data["gallery"][1]["license_name"] is None
        assert (
            client.post(
                PREFIX,
                params={"gallery_id": identifier},
                headers=key,
                json={"itinerary": draft | {"trip_title": "Another trip"}},
            ).status_code
            == 404
        )
    with TestClient(
        create_app(Settings(environment="production")),
        base_url="http://localhost",
        client=("127.0.0.1", 1234),
    ) as client:
        assert (
            client.post(
                f"{PREFIX}/manual/galleries", json={"itinerary": draft, "destination_id": "dest-1"}
            ).status_code
            == 404
        )
