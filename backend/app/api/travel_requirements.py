from collections.abc import Callable, Coroutine
from typing import Annotated, Any

from fastapi import APIRouter, Body, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute

from app.core.errors import (
    ErrorResponse,
    ValidationErrorResponse,
    ValidationIssue,
    validation_error_response,
)
from app.travel.schemas import TravelRequirementsInput, TravelValidationResult
from app.travel.service import normalize_requirements
from app.travel.validation import InvalidTravelRequirement

SAFE_MESSAGES = {
    "missing": "This field is required.",
    "string_type": "Enter text.",
    "string_too_short": "Enter non-empty text.",
    "string_too_long": "Text must contain at most {max_length} characters.",
    "list_type": "Enter an array.",
    "too_short": "Enter at least {min_length} item(s).",
    "too_long": "Enter at most {max_length} items.",
    "int_type": "Enter an integer.",
    "greater_than_equal": "Enter a value of at least {ge}.",
    "less_than_equal": "Enter a value of at most {le}.",
    "invalid_iso_date": "Enter a valid date in YYYY-MM-DD format.",
    "extra_forbidden": "Remove unsupported fields from the request.",
    "json_invalid": "Send a valid JSON object.",
    "model_attributes_type": "Send a JSON object.",
    "model_type": "Send a JSON object.",
}

CHOICE_MESSAGES = {
    "trip_type": "Choose round_trip or one_way.",
    "accommodation": "Choose auto, standard, affordable, luxury, hostel or resort.",
}


def request_issues(exc: RequestValidationError) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for error in exc.errors():
        code = error["type"]
        location = error["loc"][1:]
        field: list[str | int] = ["body"]
        if (
            code != "extra_forbidden"
            and location
            and location[0] in TravelRequirementsInput.model_fields
        ):
            field = [location[0], *(part for part in location[1:] if isinstance(part, int))]
        if code == "literal_error":
            message = CHOICE_MESSAGES.get(str(field[0]), "Choose a supported value.")
        else:
            limits = {
                key: value for key, value in error.get("ctx", {}).items() if type(value) is int
            }
            message = SAFE_MESSAGES.get(code, "Enter a valid value.").format(**limits)
        issues.append(ValidationIssue(field=field, code=code, message=message))
    return issues


class TravelValidationRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handle_request = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await handle_request(request)
            except RequestValidationError as exc:
                return validation_error_response(request, request_issues(exc))
            except InvalidTravelRequirement as exc:
                issue = ValidationIssue(field=[exc.field], code=exc.code, message=str(exc))
                return validation_error_response(request, [issue])

        return handle


router = APIRouter(
    prefix="/api/v1/travel-requirements",
    tags=["travel requirements"],
    route_class=TravelValidationRoute,
)


@router.post(
    "/validate",
    summary="Validate and normalize travel requirements",
    description=(
        "Validates city or attraction labels in the order supplied. Trims outer whitespace, "
        "removes exact duplicates and reports defaults and values derived from inclusive dates. "
        "Optional values may be omitted or null, and blank optional strings are treated as "
        "unspecified. Geographic labels and natural-language instructions are kept for later "
        "planning. This operation only validates and normalizes inputs."
    ),
    response_model_exclude_unset=True,
    max_body_size=256 * 1024,
    responses={
        413: {"model": ErrorResponse, "description": "Request body exceeds 256 KiB"},
        422: {"model": ValidationErrorResponse, "description": "Invalid travel requirements"},
    },
)
async def validate_travel_requirements(
    requirements: Annotated[
        TravelRequirementsInput,
        Body(
            openapi_examples={
                "flexible": {
                    "summary": "Mixed destinations with flexible dates",
                    "value": {
                        "starting_location": "Paris, France",
                        "destinations": ["Lyon, France", "Palais des Papes, Avignon"],
                        "traveller_count": 2,
                    },
                },
                "one_way": {
                    "summary": "One-way trip with a derived end date",
                    "value": {
                        "starting_location": "Kyoto, Japan",
                        "destinations": ["Fushimi Inari Taisha", "Nara, Japan"],
                        "traveller_count": 3,
                        "start_date": "2027-04-10",
                        "trip_duration_days": 3,
                        "trip_type": "one_way",
                        "ending_location": "Osaka, Japan",
                        "accommodation": "standard",
                        "avoid_preferences": ["overnight transport"],
                        "special_instructions": "Keep mornings quiet and plan for a long lunch.",
                    },
                },
            }
        ),
    ],
) -> TravelValidationResult:
    return normalize_requirements(requirements)
