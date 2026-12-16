import json
from hashlib import sha256
from typing import Annotated

from fastapi import APIRouter, Body, Header, Request
from fastapi.responses import JSONResponse

from app.ai.provider import AIProvider
from app.api.history_access import HistoryKey, history_store, require_history
from app.api.travel_requirements import TravelValidationRoute
from app.core.config import Settings
from app.core.errors import ErrorDetail, ErrorResponse, ValidationErrorResponse, error_response
from app.images.service import ImageRetrievalService
from app.itinerary.plan import PlanService
from app.itinerary.plan_contract import PlanRequest, PlanResponse
from app.itinerary.plan_keys import PlanKeyError, PlanKeys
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


@router.post(
    "/plan",
    summary="Generate, save and enrich an itinerary",
    response_model=PlanResponse,
    max_body_size=256 * 1024,
    responses={
        409: {"model": ErrorResponse},
        422: {"model": ValidationErrorResponse | ItineraryErrorResponse},
        502: {"model": ItineraryErrorResponse},
        503: {"model": PlanResponse | ErrorResponse | ItineraryErrorResponse},
        504: {"model": ItineraryErrorResponse},
    },
)
async def plan_itinerary(
    request: Request,
    requirements: PlanRequest,
    key: HistoryKey,
    idempotency_key: Annotated[
        str | None, Header(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
    ] = None,
) -> PlanResponse | JSONResponse:
    store = (
        require_history(request, key)
        if idempotency_key is not None
        else history_store(request, key, optional=True)
    )
    settings: Settings = request.app.state.settings
    provider: AIProvider = request.app.state.ai_provider
    images: ImageRetrievalService = request.app.state.image_service
    service = PlanService(
        ItineraryGenerationService(provider, settings=settings),
        images,
        store,
        settings.itinerary_plan_image_timeout_seconds,
    )
    original = dict(await request.json())
    original.pop("images_per_site", None)
    inputs = TravelRequirementsInput.model_validate_json(
        requirements.model_dump_json(exclude={"images_per_site"}, exclude_unset=True)
    )
    request_id: str = request.state.request_id
    images_per_site = requirements.images_per_site

    async def execute() -> PlanResponse:
        return await service.plan(
            inputs, original, request_id=request_id, images_per_site=images_per_site
        )

    if idempotency_key is None:
        result = await execute()
    else:
        assert store is not None
        entries: PlanKeys = request.app.state.plan_keys
        fingerprint = sha256(
            json.dumps([original, images_per_site], sort_keys=True, separators=(",", ":")).encode()
        ).digest()
        try:
            result, replayed = await entries.run(
                (store.owner_hash, sha256(idempotency_key.encode()).digest()), fingerprint, execute
            )
        except PlanKeyError as exc:
            return error_response(request, exc.status, exc.code, str(exc))
        if replayed:
            if result.itinerary_id is not None:
                await store.require_saved(result.itinerary_id)
            result = result.model_copy(update={"request_id": request_id, "replayed": True})
    if result.outcome == "persistence_failed":
        return JSONResponse(status_code=503, content=result.model_dump(mode="json"))
    return result
