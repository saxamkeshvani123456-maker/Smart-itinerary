from dataclasses import dataclass

from app.core.config import Settings

MAX_ITINERARY_DAYS = 14


@dataclass(frozen=True, slots=True)
class ItineraryGenerationProfile:
    max_output_tokens: int
    attempt_timeout_seconds: float
    overall_timeout_seconds: float
    max_retries: int = 1


def recommend_generation_profile(
    duration_days: int | None, settings: Settings | None = None
) -> ItineraryGenerationProfile | None:
    """Reserve some time for a retry or correction within one shared deadline."""
    short, medium, long = (
        (
            settings.itinerary_short_timeout_seconds,
            settings.itinerary_medium_timeout_seconds,
            settings.itinerary_long_timeout_seconds,
        )
        if settings is not None
        else (75, 120, 180)
    )
    if duration_days is None:
        return ItineraryGenerationProfile(16384, long * 0.75, long)
    if duration_days <= 0:
        raise ValueError("Duration must be positive when known.")
    if duration_days <= 3:
        return ItineraryGenerationProfile(4096, short * 0.8, short)
    if duration_days <= 7:
        return ItineraryGenerationProfile(8192, medium * 0.75, medium)
    if duration_days <= MAX_ITINERARY_DAYS:
        return ItineraryGenerationProfile(16384, long * 0.75, long)
    return None
