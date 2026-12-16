"""Synthetic fixtures used by database regression tests and the benchmark."""

import io
from random import Random

from PIL import Image

from app.itinerary.evaluation_cases import CASES, fixture_itinerary
from app.itinerary.report import ItineraryValidationReport, ValidationMetrics
from app.itinerary.service import GeneratedItinerary, GenerationMetadata
from app.travel.service import normalize_requirements


def draft() -> GeneratedItinerary:
    case = next(case for case in CASES if case.name == "fixed-dates")
    return GeneratedItinerary(
        request_id="synthetic",
        itinerary=fixture_itinerary(case),
        normalized_requirements=normalize_requirements(case.inputs).normalized_requirements,
        generation=GenerationMetadata(
            model=None,
            duration_ms=0,
            provider_attempt_count=1,
            correction_count=0,
            token_usage=None,
            token_usage_complete=False,
        ),
        validation=ItineraryValidationReport(
            internal_consistency="passed",
            request_constraints="passed",
            metrics=ValidationMetrics(requested_destinations=1),
        ),
    )


def jpeg() -> bytes:
    width, height = 1920, 1280
    pixels = Random(64).randbytes(width * height)
    with Image.frombytes("L", (width, height), pixels) as image:
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=88)
        return buffer.getvalue()
