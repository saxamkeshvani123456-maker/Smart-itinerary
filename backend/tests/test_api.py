import json
import logging
from uuid import UUID

import httpx
import pytest
from fastapi import HTTPException

from app.core.config import Settings
from app.main import create_app

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_health_assigns_a_unique_request_id() -> None:
    transport = httpx.ASGITransport(app=create_app(Settings()))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        first = await client.get("/health", headers={"X-Request-ID": "client-supplied"})
        second = await client.get("/health")

    assert first.status_code == second.status_code == 200
    assert first.json() == {"status": "ok"}
    first_id = first.headers["X-Request-ID"]
    assert UUID(first_id).version == 4
    assert first_id != second.headers["X-Request-ID"]


async def test_status_and_openapi_use_configured_metadata() -> None:
    settings = Settings(name="Test Itinerary", version="1.2.3", environment="test")
    transport = httpx.ASGITransport(app=create_app(settings))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        status = await client.get("/api/v1/status")
        docs = await client.get("/docs")
        schema = await client.get("/openapi.json")

    assert status.status_code == 200
    assert status.json() == {
        "status": "ok",
        "name": "Test Itinerary",
        "version": "1.2.3",
        "environment": "test",
    }
    assert docs.status_code == 200
    assert "/openapi.json" in docs.text
    assert schema.status_code == 200
    assert schema.json()["info"]["title"] == settings.name
    assert {"/health", "/api/v1/status"} <= schema.json()["paths"].keys()
    assert "ErrorResponse" in schema.json()["components"]["schemas"]


async def test_router_errors_use_the_same_response_format() -> None:
    transport = httpx.ASGITransport(app=create_app(Settings()))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        missing = await client.get("/missing")
        wrong_method = await client.post("/health")

    assert missing.status_code == 404
    assert missing.json() == {
        "error": {"code": "http_404", "message": "Not Found"},
        "request_id": missing.headers["X-Request-ID"],
    }
    assert wrong_method.status_code == 405
    assert "GET" in wrong_method.headers["Allow"]
    assert wrong_method.json()["request_id"] == wrong_method.headers["X-Request-ID"]


async def test_validation_and_http_errors_hide_internal_details() -> None:
    app = create_app(Settings())

    @app.get("/validation/{count}")
    async def validation(count: int) -> int:
        return count

    @app.get("/failure")
    async def failure() -> None:
        raise HTTPException(status_code=503, detail="private upstream details")

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        invalid = await client.get("/validation/private-input")
        unavailable = await client.get("/failure")

    assert invalid.status_code == 422
    assert invalid.json() == {
        "error": {
            "code": "validation_error",
            "message": "The request contains invalid or missing data.",
        },
        "request_id": invalid.headers["X-Request-ID"],
    }
    assert unavailable.status_code == 503
    assert unavailable.json()["error"]["code"] == "internal_server_error"
    assert "private upstream details" not in unavailable.text


async def test_unexpected_errors_stay_safe_with_debug_enabled(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = create_app(Settings(debug=True))

    @app.get("/broken")
    async def broken() -> None:
        raise RuntimeError("private connection string")

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/broken?token=private-query")

    assert response.status_code == 500
    request_id = response.headers["X-Request-ID"]
    assert response.json() == {
        "error": {"code": "internal_server_error", "message": "An unexpected error occurred."},
        "request_id": request_id,
    }
    records = [record for record in caplog.records if record.name == "smart_itinerary.requests"]
    assert len(records) == 1
    event = json.loads(records[0].getMessage())
    assert records[0].levelno == logging.ERROR
    assert event["request_id"] == request_id
    assert event["status"] == 500
    assert event["route"] == "/broken"
    assert event["exception_type"] == "RuntimeError"
    assert "private" not in records[0].getMessage()
