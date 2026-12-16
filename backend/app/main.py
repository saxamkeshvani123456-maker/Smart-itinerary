from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from app.ai.errors import AIProviderError
from app.ai.gemini import GeminiProvider
from app.api.database import router as database_router
from app.api.images import router as images_router
from app.api.itineraries import handle_generation_error
from app.api.itineraries import router as itineraries_router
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
from app.db.database import Database
from app.images.manual import ManualImageStore
from app.images.service import ImageRetrievalService
from app.itinerary.service import ItineraryGenerationError


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        provider = GeminiProvider(config)
        image_service = ImageRetrievalService()
        manual_image_store = (
            ManualImageStore(config.image_database_path)
            if config.environment == "development"
            and config.host in {"localhost", "127.0.0.1", "::1"}
            else None
        )
        application.state.ai_provider = provider
        application.state.image_service = image_service
        application.state.manual_image_store = manual_image_store
        database = Database(config)
        application.state.database = database
        try:
            yield
        finally:
            try:
                await database.aclose()
            finally:
                await image_service.aclose()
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
    application.add_exception_handler(ItineraryGenerationError, handle_generation_error)
    application.include_router(status_router(config))
    application.include_router(travel_requirements_router)
    application.include_router(itineraries_router)
    application.include_router(images_router)
    application.include_router(database_router)
    return application


app = create_app()
