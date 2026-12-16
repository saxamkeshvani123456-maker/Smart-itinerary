from typing import Annotated

from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from app.ai.provider import AIProvider
from app.api.history_access import HistoryKey, history_store
from app.api.travel_requirements import TravelValidationRoute
from app.core.config import Settings
from app.core.errors import ErrorDetail, ErrorResponse, ValidationErrorResponse
from app.itinerary.report import ItineraryValidationReport
from app.itinerary.service import (
    GeneratedItinerary,
    GenerationMetadata,
    ItineraryGenerationError,
    ItineraryGenerationService,
)
from app.travel.schemas import TravelRequirementsInput


class ItineraryErrorResponse(ErrorResponse):
    generation: GenerationMetadata | None = None
    validation: ItineraryValidationReport | None = None


async def handle_generation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ItineraryGenerationError)
    body = ItineraryErrorResponse(
        error=ErrorDetail(code=exc.code, message=str(exc)),
        request_id=request.state.request_id,
        generation=exc.generation,
        validation=exc.validation,
    )
    return JSONResponse(
        status_code=exc.http_status, content=body.model_dump(mode="json", exclude_none=True)
    )


router = APIRouter(
    prefix="/api/v1/itineraries",
    tags=["itineraries"],
    route_class=TravelValidationRoute,
)


@router.post(
    "/generate",
    summary="Generate an independently checked itinerary draft",
    description=(
        "Uses the configured Gemini model with normalized travel requirements. A successful "
        "response contains a draft, a clarification request or an infeasibility explanation. "
        "The validation report covers internal consistency and checkable request constraints."
    ),
    max_body_size=256 * 1024,
    responses={
        413: {"model": ErrorResponse, "description": "Request body exceeds 256 KiB."},
        422: {
            "model": ValidationErrorResponse | ItineraryErrorResponse,
            "description": "Invalid input, unsupported duration, or provider safety block.",
        },
        502: {
            "model": ItineraryErrorResponse,
            "description": "Provider response or draft validation failure.",
        },
        503: {
            "model": ItineraryErrorResponse,
            "description": "Provider unavailable or unconfigured.",
        },
        504: {
            "model": ItineraryErrorResponse,
            "description": "Provider or generation deadline elapsed.",
        },
    },
)
async def generate_itinerary(
    request: Request,
    key: HistoryKey,
    requirements: Annotated[
        TravelRequirementsInput,
        Body(
            examples=[
                {
                    "starting_location": "Ahmedabad, India",
                    "destinations": ["Jaipur, Rajasthan"],
                    "traveller_count": 2,
                }
            ]
        ),
    ],
) -> GeneratedItinerary:
    store = history_store(request, key, optional=True)
    provider: AIProvider = request.app.state.ai_provider
    settings: Settings = request.app.state.settings
    draft = await ItineraryGenerationService(provider, settings=settings).generate(
        requirements, request_id=request.state.request_id
    )
    if store is not None and draft.itinerary.planning_status == "draft":
        draft.itinerary_id = await store.save(await request.json(), draft)
    return draft
