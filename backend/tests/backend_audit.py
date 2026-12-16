"""Measure local hot paths with synthetic data and no external provider calls."""

import asyncio
import json
import tracemalloc
from collections.abc import Callable
from functools import partial
from time import perf_counter

import httpx
from db_benchmark import summary
from db_workload import draft, jpeg
from test_images import _commons_page, _commons_response, _destination

from app.images.manual import optimize_photo
from app.images.service import ImageRetrievalService
from app.itinerary.evaluation_cases import CASES, fixture_itinerary
from app.itinerary.plan_contract import PlanRequest, PlanResponse
from app.itinerary.prompts import build_generation_prompt
from app.itinerary.quality import review_quality
from app.itinerary.schemas import ItineraryResult
from app.itinerary.validation import validate_itinerary
from app.travel.schemas import NormalizedTravelRequirements, TravelRequirementsInput
from app.travel.service import normalize_requirements


def sample(operation: Callable[[], object], count: int) -> dict[str, float | int]:
    operation()
    times = []
    for _ in range(count):
        begin = perf_counter()
        operation()
        times.append((perf_counter() - begin) * 1000)
    return summary(times)


async def measure_cache() -> dict[str, object]:
    requests = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        return httpx.Response(200, json=_commons_response(_commons_page()))

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        images = ImageRetrievalService(client)
        try:
            place = _destination()
            begin = perf_counter()
            await images.retrieve(place, images_per_site=1)
            cold_ms = round((perf_counter() - begin) * 1000, 3)
            hits = []
            for _ in range(50):
                begin = perf_counter()
                await images.retrieve(place, images_per_site=1)
                hits.append((perf_counter() - begin) * 1000)
        finally:
            await images.aclose()
    return {"cold_mock_ms": cold_ms, "hits": summary(hits), "provider_requests": requests}


def checks(plan: ItineraryResult, requirements: NormalizedTravelRequirements) -> None:
    validate_itinerary(plan, requirements)
    review_quality(plan, requirements, 0)


def main() -> None:
    case = next(case for case in CASES if case.name == "same-city-attractions")
    durations: dict[str, object] = {}
    for days in (1, 5, 14):
        current = (
            case
            if days != 1
            else next(item for item in CASES if item.name == "mandatory-attraction")
        )
        inputs = current.inputs.model_copy(update={"trip_duration_days": days})
        evaluation = current.__class__(
            current.name, inputs, current.places, current.expected, False
        )
        plan = fixture_itinerary(evaluation)
        requirements = normalize_requirements(inputs).normalized_requirements
        compact = build_generation_prompt(requirements).user_input
        legacy = json.dumps(json.loads(compact), ensure_ascii=False)

        response = PlanResponse.model_validate(
            dict(draft()) | {"outcome": "draft", "itinerary": plan, "total_duration_ms": 0}
        )
        tracemalloc.start()
        try:
            encoded = response.model_dump_json()
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        durations[str(days)] = {
            "deterministic_checks": sample(partial(checks, plan, requirements), 60),
            "serialization": sample(response.model_dump_json, 60),
            "json_response_bytes": len(encoded.encode()),
            "serialization_python_peak_bytes": peak,
            "provider_input_bytes_before_after": [len(legacy.encode()), len(compact.encode())],
        }

    payload = jpeg()
    request = PlanRequest.model_validate(case.inputs.model_dump(mode="json"))

    def redundant_request_round_trip() -> object:
        return TravelRequirementsInput.model_validate_json(
            request.model_dump_json(exclude={"images_per_site"}, exclude_unset=True)
        )

    print(
        json.dumps(
            {
                "duration_days": durations,
                "removed_request_round_trip": sample(redundant_request_round_trip, 120),
                "optimize_1920x1280_jpeg": sample(lambda: optimize_photo(payload), 12),
                "cache": asyncio.run(measure_cache()),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
