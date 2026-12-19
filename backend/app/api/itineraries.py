import json
import logging
import re
from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import sha256
from typing import Annotated

from fastapi import APIRouter, Body, Header, Request
from fastapi.responses import JSONResponse

from app.ai.provider import AIProvider
from app.api.history_access import HistoryKey, history_store, local_history_owner, require_history
from app.api.travel_requirements import TravelValidationRoute
from app.core.config import Settings
from app.core.errors import ErrorDetail, ErrorResponse, ValidationErrorResponse, error_response
from app.images.service import ImageRetrievalService
from app.itinerary.diagnostic import inspect_generation, redact_debug_credentials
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

logger = logging.getLogger("smart_itinerary.itinerary")
_SAFE_PATH_SEGMENT = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")


def _safe_path_part(part: str | int) -> str | int:
    if isinstance(part, int) and not isinstance(part, bool):
        return part
    if isinstance(part, str) and _SAFE_PATH_SEGMENT.fullmatch(part):
        return part
    return "[redacted]"


def _log_generation_failure(request: Request, exc: ItineraryGenerationError) -> None:
    try:
        level = logging.ERROR if exc.http_status >= 500 else logging.WARNING
        payload: dict[str, object] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": logging.getLevelName(level),
            "event": "itinerary_generation_failed",
            "request_id": getattr(request.state, "request_id", None),
            "route": getattr(request.scope.get("route"), "path", None),
            "code": exc.code,
            "http_status": exc.http_status,
            "correction_state": exc.correction_state,
        }
        if exc.generation is not None:
            gen = exc.generation
            payload.update(
                {
                    "prompt_version": gen.prompt_version,
                    "model": gen.model,
                    "duration_ms": gen.duration_ms,
                    "provider_attempt_count": gen.provider_attempt_count,
                    "correction_count": gen.correction_count,
                    "token_usage": (
                        asdict(gen.token_usage) if gen.token_usage is not None else None
                    ),
                    "token_usage_complete": gen.token_usage_complete,
                    "structured_output_failure_count": len(gen.structured_output_failures),
                }
            )
        if exc.validation is not None:
            errors = exc.validation.errors
            payload["validation_error_count"] = len(errors)
            payload["validation_issues"] = [
                {
                    "code": issue.code,
                    "area": issue.area,
                    "path": [_safe_path_part(segment) for segment in issue.path],
                    "auto_correctable": issue.auto_correctable,
                }
                for issue in errors[:24]
            ]
            payload["validation_metrics"] = exc.validation.metrics.model_dump(mode="json")
        logger.log(level, json.dumps(payload))
    except Exception:
        # Logging failures must never interfere with API error responses.
        pass


class ItineraryErrorResponse(ErrorResponse):
    generation: GenerationMetadata | None = None
    validation: ItineraryValidationReport | None = None


async def handle_generation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ItineraryGenerationError)
    _log_generation_failure(request, exc)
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


@router.post("/debug", include_in_schema=False, max_body_size=256 * 1024)
async def debug_itinerary(
    request: Request, requirements: TravelRequirementsInput, key: HistoryKey
) -> JSONResponse:
    # The existing owner key is established only for loopback development instances.
    local_history_owner(request, key)
    settings: Settings = request.app.state.settings
    provider: AIProvider = request.app.state.ai_provider
    result = await inspect_generation(provider, settings, requirements, request.state.request_id)
    return JSONResponse(
        content=redact_debug_credentials(result, settings),
        headers={"Cache-Control": "private, no-store"},
    )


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
    request_id: str = request.state.request_id
    images_per_site = requirements.images_per_site

    async def execute() -> PlanResponse:
        return await service.plan(
            requirements, original, request_id=request_id, images_per_site=images_per_site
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
            result = result.model_copy(update={"request_id": request_id, "replayed": True})
            if result.itinerary_id is not None:
                result.refresh_saved(await store.get(result.itinerary_id), images_per_site)
    if result.outcome == "persistence_failed":
        return JSONResponse(status_code=503, content=result.model_dump(mode="json"))
    return result
