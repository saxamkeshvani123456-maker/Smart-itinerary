import argparse
import asyncio
import json
from time import perf_counter
from uuid import uuid4

from pydantic import BaseModel

from app.ai.gemini import GeminiProvider
from app.ai.provider import AIProvider, GenerationOptions, GenerationResult
from app.core.config import Settings
from app.core.observability import current_request_id
from app.itinerary.evaluation_cases import CASES, EvaluationCase, fixture_itinerary
from app.itinerary.report import ItineraryValidationReport
from app.itinerary.service import (
    GenerationMetadata,
    ItineraryGenerationError,
    ItineraryGenerationService,
)


class FixtureProvider:
    def __init__(self, case: EvaluationCase) -> None:
        self.case = case

    async def generate_structured[T: BaseModel](
        self,
        *,
        system_instruction: str,
        user_input: str | BaseModel,
        response_schema: type[T],
        options: GenerationOptions | None = None,
    ) -> GenerationResult[T]:
        started = perf_counter()
        text = fixture_itinerary(self.case).model_dump_json()
        result = response_schema.model_validate_json(text, strict=True)
        return GenerationResult(
            result,
            "offline-fixture",
            None,
            1,
            round((perf_counter() - started) * 1000, 2),
        )


def _measures(validation: ItineraryValidationReport | None) -> dict[str, object]:
    if validation is None:
        return {}
    return {
        **validation.metrics.model_dump(),
        "request_constraints": validation.request_constraints,
        "provenance_repairs": validation.provenance_repairs,
        "internal_consistency": validation.internal_consistency,
        "issues": [issue.model_dump(exclude_none=True) for issue in validation.issues],
    }


async def evaluate_case(
    case: EvaluationCase, provider: AIProvider, *, live: bool
) -> dict[str, object]:
    correlation = uuid4().hex
    token = current_request_id.set(correlation)
    started = perf_counter()
    outcome: str
    generation: GenerationMetadata | None
    report: ItineraryValidationReport | None
    schema_valid: bool | None
    try:
        answer = await ItineraryGenerationService(provider).generate(
            case.inputs, request_id=correlation
        )
        outcome = answer.itinerary.planning_status
        generation = answer.generation
        report = answer.validation
        schema_valid = True
    except ItineraryGenerationError as exc:
        outcome = exc.code
        generation = exc.generation
        report = exc.validation
        schema_valid = (
            False
            if exc.code in {"ai_truncated_output", "ai_invalid_output", "ai_empty_output"}
            else True
            if report is not None
            else None
        )
    finally:
        current_request_id.reset(token)
    return {
        "case": case.name,
        "mode": "live" if live else "offline_fixture",
        "request_id": correlation,
        "outcome": outcome,
        "expected_for_fixture": case.expected,
        "matches_fixture_expectation": outcome == case.expected,
        "schema_valid": schema_valid,
        "truncated": outcome == "ai_truncated_output",
        "elapsed_ms": round((perf_counter() - started) * 1000, 2),
        "generation": generation.model_dump(mode="json") if generation else None,
        "correction_count": generation.correction_count if generation else 0,
        "metrics": _measures(report),
        "fixture_mandatory_attractions": sum(place.kind == "attraction" for place in case.places),
        "factual_accuracy": "unverified",
        "route_feasibility": "unverified",
    }


async def _run(args: argparse.Namespace) -> int:
    selected = [case for case in CASES if args.case is None or args.case == case.name]
    reports = []
    if args.live:
        settings = Settings()
        provider = GeminiProvider(settings)
        try:
            reports.append(await evaluate_case(selected[0], provider, live=True))
        finally:
            await provider.aclose()
    else:
        for case in selected:
            reports.append(await evaluate_case(case, FixtureProvider(case), live=False))
    print(
        json.dumps(
            {
                "case_count": len(reports),
                "corrections": sum(
                    count
                    for report in reports
                    if isinstance(count := report["correction_count"], int)
                ),
                "cases": reports,
            },
            indent=2,
        )
    )
    return int(any(not report["matches_fixture_expectation"] for report in reports))


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate itinerary generation and validation.")
    parser.add_argument("--case", choices=[case.name for case in CASES])
    parser.add_argument("--live", action="store_true", help="Make one authorized live evaluation.")
    args = parser.parse_args()
    if args.live and args.case not in {case.name for case in CASES if case.live}:
        parser.error("--live requires one of: single-city, mixed-destinations, fixed-dates")
    raise SystemExit(asyncio.run(_run(args)))


if __name__ == "__main__":
    main()
