from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import Environment, Settings


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class StatusResponse(HealthResponse):
    name: str
    version: str
    environment: Environment


def status_router(settings: Settings) -> APIRouter:
    router = APIRouter(tags=["system"])

    @router.get("/health")
    async def health() -> HealthResponse:
        return HealthResponse()

    @router.get("/api/v1/status")
    async def status() -> StatusResponse:
        return StatusResponse(
            name=settings.name, version=settings.version, environment=settings.environment
        )

    return router
