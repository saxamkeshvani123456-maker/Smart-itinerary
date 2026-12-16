from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.core.errors import ErrorResponse, error_response
from app.db.database import Database, DatabaseUnavailable

router = APIRouter(prefix="/api/v1", tags=["status"])


class DatabaseStatus(BaseModel):
    status: Literal["connected"] = "connected"


async def handle_database_unavailable(request: Request, exc: Exception) -> JSONResponse:
    return error_response(
        request, 503, "database_unavailable", "PostgreSQL connection or storage is unavailable."
    )


@router.get(
    "/status/database",
    response_model=DatabaseStatus,
    responses={503: {"model": ErrorResponse}},
)
async def database_status(request: Request) -> DatabaseStatus | JSONResponse:
    database: Database | None = getattr(request.app.state, "database", None)
    if database is not None:
        try:
            await database.check()
        except DatabaseUnavailable:
            pass
        else:
            return DatabaseStatus()
    return error_response(
        request, 503, "database_unavailable", "PostgreSQL connection is unavailable."
    )
