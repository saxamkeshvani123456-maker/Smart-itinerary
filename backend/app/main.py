from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from app.ai.errors import AIProviderError
from app.ai.gemini import GeminiProvider
from app.api.status import status_router
from app.api.travel_requirements import router as travel_requirements_router
from app.core.config import Settings
from app.core.errors import (
    ErrorResponse,
    handle_ai_error,
    handle_http_error,
    handle_validation_error,
)
from app.core.observability import RequestMiddleware


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        provider = GeminiProvider(config)
        application.state.ai_provider = provider
        try:
            yield
        finally:
            await provider.aclose()

    application = FastAPI(
        title=config.name,
        version=config.version,
        lifespan=lifespan,
        responses={500: {"model": ErrorResponse, "description": "Internal server error"}},
    )
    application.add_middleware(RequestMiddleware)
    application.add_exception_handler(HTTPException, handle_http_error)
    application.add_exception_handler(RequestValidationError, handle_validation_error)
    application.add_exception_handler(AIProviderError, handle_ai_error)
    application.include_router(status_router(config))
    application.include_router(travel_requirements_router)
    return application


app = create_app()
