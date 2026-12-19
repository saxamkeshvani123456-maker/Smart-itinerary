from typing import Any

from app.ai.errors import AIProviderError
from app.ai.provider import AIProvider, GenerationOptions
from app.core.config import Settings
from app.itinerary.generation_profile import recommend_generation_profile
from app.itinerary.metadata import MetadataPreparation
from app.itinerary.prompts import build_generation_prompt
from app.itinerary.schemas import ItineraryResult
from app.itinerary.validation import validate_itinerary
from app.travel.schemas import TravelRequirementsInput
from app.travel.service import normalize_requirements


async def inspect_generation(
    provider: AIProvider, settings: Settings, inputs: TravelRequirementsInput, request_id: str
) -> dict[str, Any]:
    """One isolated generation with no correction, schedule repair, saving or enrichment."""
    requirements = normalize_requirements(inputs).normalized_requirements
    prompt = build_generation_prompt(requirements)
    profile = recommend_generation_profile(requirements.trip_duration_days, settings)
    report: dict[str, Any] = {
        "request_id": request_id,
        "debug_only": True,
        "prompt_version": prompt.version,
        "model": settings.gemini_model,
        "system_instruction": prompt.system_instruction,
        "user_input": prompt.user_input,
        "response_schema": ItineraryResult.model_json_schema(),
        "raw_response": None,
        "draft": None,
        "validation": None,
        "error": None,
        "provider_attempt_count": 0,
    }
    if profile is None:
        report["error"] = {"code": "itinerary_duration_unsupported", "http_status": 422}
        return report

    def capture(text: str) -> None:
        report["raw_response"] = text

    try:
        result = await provider.generate_structured(
            system_instruction=prompt.system_instruction,
            user_input=prompt.user_input,
            response_schema=ItineraryResult,
            options=GenerationOptions(
                profile.max_output_tokens,
                profile.attempt_timeout_seconds,
                profile.overall_timeout_seconds,
                0,
                prepare_output=MetadataPreparation(requirements.destinations),
                capture_response=capture,
            ),
        )
        report["provider_attempt_count"] = result.attempts
        report["model"] = result.model
        report["draft"] = result.output.model_dump(mode="json")
        report["validation"] = validate_itinerary(result.output, requirements).model_dump(
            mode="json"
        )
    except AIProviderError as exc:
        report["provider_attempt_count"] = exc.attempts
        report["error"] = {
            "code": exc.code,
            "http_status": exc.http_status,
            "upstream_status": exc.upstream_status,
            "diagnostics": exc.diagnostics.model_dump(mode="json") if exc.diagnostics else None,
        }
    return report


def redact_debug_credentials(value: Any, settings: Settings) -> Any:
    """Protect configured credentials even if they appear in a generated response."""
    secrets = [
        secret.get_secret_value()
        for secret in (settings.gemini_api_key, settings.itinerary_access_key, settings.db_password)
        if secret and secret.get_secret_value()
    ]

    def redact(item: Any) -> Any:
        if isinstance(item, str):
            for secret in secrets:
                item = item.replace(secret, "[redacted]")
            return item
        if isinstance(item, list):
            return [redact(child) for child in item]
        if isinstance(item, dict):
            return {key: redact(child) for key, child in item.items()}
        return item

    return redact(value)
