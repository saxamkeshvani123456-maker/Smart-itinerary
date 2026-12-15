from dataclasses import dataclass

MAX_ITINERARY_DAYS = 14


@dataclass(frozen=True, slots=True)
class ItineraryGenerationProfile:
    max_output_tokens: int
    attempt_timeout_seconds: float
    overall_timeout_seconds: float
    max_retries: int = 1


def recommend_generation_profile(duration_days: int | None) -> ItineraryGenerationProfile | None:
    """Select limits for a single itinerary draft."""
    if duration_days is None:
        return ItineraryGenerationProfile(16384, 70, 90)
    if duration_days <= 0:
        raise ValueError("Duration must be positive when known.")
    if duration_days <= 3:
        return ItineraryGenerationProfile(4096, 25, 35)
    if duration_days <= 7:
        return ItineraryGenerationProfile(8192, 45, 60)
    if duration_days <= MAX_ITINERARY_DAYS:
        return ItineraryGenerationProfile(16384, 70, 90)
    return None
