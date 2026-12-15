from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from app.api.status import status_router
from app.api.travel_requirements import router as travel_requirements_router
from app.core.config import Settings
from app.core.errors import ErrorResponse, handle_http_error, handle_validation_error
from app.core.observability import RequestMiddleware


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    application = FastAPI(
        title=settings.name,
        version=settings.version,
        responses={500: {"model": ErrorResponse, "description": "Internal server error"}},
    )
    application.add_middleware(RequestMiddleware)
    application.add_exception_handler(HTTPException, handle_http_error)
    application.add_exception_handler(RequestValidationError, handle_validation_error)
    application.include_router(status_router(settings))
    application.include_router(travel_requirements_router)
    return application


app = create_app()
