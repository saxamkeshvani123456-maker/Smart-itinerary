import asyncio
import json
import logging
from collections import deque
from dataclasses import replace
from datetime import date
from typing import Any

import httpx
import pytest
from google.genai.types import GenerateContentResponse
from pydantic import BaseModel

from app.ai.errors import AIProviderError, Failure
from app.ai.gemini import GeminiProvider
from app.ai.parsing import parse_output
from app.ai.provider import GenerationOptions, GenerationResult, TokenUsage
from app.core.config import Settings
from app.itinerary.evaluate import FixtureProvider, evaluate_case
from app.itinerary.evaluation_cases import CASES, EvaluationCase, Place, fixture_itinerary
from app.itinerary.generation_profile import ItineraryGenerationProfile
from app.itinerary.prompts import build_generation_prompt
from app.itinerary.provenance import reconcile_provenance
from app.itinerary.quality import review_quality
from app.itinerary.repairs import repair_draft, repair_draft_with_telemetry
from app.itinerary.schemas import (
    AccommodationPlan,
    Activity,
    ActivityTiming,
    Destination,
    ItineraryResult,
)
from app.itinerary.service import ItineraryGenerationError, ItineraryGenerationService
from app.itinerary.validation import validate_itinerary
from app.main import create_app
from app.travel.schemas import TravelRequirementsInput
from app.travel.service import normalize_requirements

pytestmark = pytest.mark.anyio
PATH = "/api/v1/itineraries/generate"
CASE_BY_NAME = {case.name: case for case in CASES}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class ScriptedProvider:
    def __init__(self, *replies: tuple[ItineraryResult, int] | AIProviderError) -> None:
        self.replies = deque(replies)
        self.calls: list[tuple[str | BaseModel, GenerationOptions | None]] = []
        self.instructions: list[str] = []

    async def generate_structured[T: BaseModel](
        self,
        *,
        system_instruction: str,
        user_input: str | BaseModel,
        response_schema: type[T],
        options: GenerationOptions | None = None,
    ) -> GenerationResult[T]:
        self.calls.append((user_input, options))
        self.instructions.append(system_instruction)
        reply = self.replies.popleft()
        if isinstance(reply, AIProviderError):
            raise reply
        plan, attempts = reply
        output = response_schema.model_validate_json(plan.model_dump_json(), strict=True)
        return GenerationResult(output, "stub-model", TokenUsage(10, 20, 30), attempts, 1)


def _validate(case: EvaluationCase, plan: ItineraryResult) -> set[str]:
    requirements = normalize_requirements(case.inputs).normalized_requirements
    return {issue.code for issue in validate_itinerary(plan, requirements).issues}


async def _post(
    case: EvaluationCase, provider: ScriptedProvider | GeminiProvider
) -> httpx.Response:
    app = create_app()
    app.state.ai_provider = provider
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.post(PATH, json=case.inputs.model_dump(mode="json"))


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
async def test_offline_evaluation_matrix(case: EvaluationCase) -> None:
    report = await evaluate_case(case, FixtureProvider(case), live=False)
    assert report["outcome"] == case.expected
    assert report["factual_accuracy"] == report["route_feasibility"] == "unverified"
    if case.expected == "draft":
        metrics = report["metrics"]
        assert isinstance(metrics, dict)
        assert metrics["covered_destinations"] == len(case.places)
        assert metrics["scheduled_mandatory_attractions"] == sum(
            place.kind == "attraction" for place in case.places
        )
        assert metrics["date_consistent"] and metrics["duration_consistent"]
        assert metrics["schedule_conflicts"] == 0


async def test_api_correction_revalidates_and_uses_remaining_attempt_budget() -> None:
    case = CASE_BY_NAME["mandatory-attraction"]
    wrong = fixture_itinerary(case)
    assert wrong.trip_overview is not None
    wrong.trip_overview.traveller_count = 3
    provider = ScriptedProvider((wrong, 2), (fixture_itinerary(case), 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["request_id"] == response.headers["X-Request-ID"]
    assert data["generation"]["prompt_version"] == "itinerary-v1.5.1"
    assert data["generation"]["provider_attempt_count"] == 3
    assert data["generation"]["correction_count"] == 1
    assert data["generation"]["token_usage"]["total_tokens"] == 60
    assert data["generation"]["token_usage_complete"] is False
    assert data["itinerary"]["trip_overview"]["traveller_count"] == 2
    first, second = provider.calls
    assert first[1] is not None and second[1] is not None
    assert first[1].max_output_tokens == 16384
    assert first[1].attempt_timeout_seconds == 135
    assert first[1].max_retries == 1 and second[1].max_retries == 0
    assert second[1].overall_timeout_seconds < first[1].overall_timeout_seconds <= 180
    assert isinstance(second[0], str)
    correction = json.loads(second[0])
    assert correction["requirements"]["traveller_count"] == 2
    assert correction["issues"][0]["code"] == "traveller_count"


async def test_city_only_prompt_requires_separate_sightseeing_attraction() -> None:
    base = CASE_BY_NAME["single-city"]
    case = replace(base, inputs=base.inputs.model_copy(update={"trip_duration_days": 4}))
    wrong = fixture_itinerary(case)
    city = wrong.destinations[0]
    visit = (
        wrong.days[3]
        .activities[0]
        .model_copy(
            update={
                "activity_type": "sightseeing",
                "name": "Visit Amber Fort",
                "location": "Jaipur",
                "destination_id": city.destination_id,
                "mandatory": False,
            }
        )
    )
    wrong.days[3].activities[0] = visit
    requirements = normalize_requirements(case.inputs).normalized_requirements
    assert any(
        issue.code == "sightseeing_reference"
        for issue in validate_itinerary(wrong, requirements).errors
    )
    recovered = repair_draft(wrong, requirements)
    assert not validate_itinerary(recovered, requirements).errors
    discovered = recovered.destinations[-1]
    assert discovered.recognized_name == "Amber Fort"
    assert discovered.image_search is not None
    assert recovered.days[3].activities[0].destination_id == discovered.destination_id

    right = wrong.model_copy(deep=True)
    fort = (
        fixture_itinerary(CASE_BY_NAME["mandatory-attraction"])
        .destinations[0]
        .model_copy(
            update={
                "destination_id": "dest-2",
                "source": "discovered",
                "original_destination": None,
                "request_ref": None,
                "mandatory": False,
            }
        )
    )
    right.destinations.append(fort)
    right.days[3].activities[0] = visit.model_copy(update={"destination_id": fort.destination_id})
    provider = ScriptedProvider((right, 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    assert len(provider.calls) == 1
    assert (
        "For every sightseeing activity, list the place visited separately"
        in provider.instructions[0]
    )
    assert "never to the parent city or region ID" in provider.instructions[0]
    body = response.json()
    assert body["generation"]["correction_count"] == 0
    assert body["itinerary"]["days"][3]["activities"][0]["destination_id"] == fort.destination_id


async def test_failed_correction_returns_safe_error_without_the_rejected_draft() -> None:
    case = CASE_BY_NAME["mandatory-attraction"]
    wrong = fixture_itinerary(case)
    assert wrong.trip_overview is not None
    wrong.trip_title = "PRIVATE DRAFT CONTENT"
    wrong.trip_overview.traveller_count = 3
    provider = ScriptedProvider((wrong, 1), (wrong, 2))
    response = await _post(case, provider)
    assert response.status_code == 502 and len(provider.calls) == 2
    body = response.json()
    assert body["error"]["code"] == "itinerary_validation_failed"
    assert body["generation"]["provider_attempt_count"] == 3
    assert body["validation"]["request_constraints"] == "failed"
    assert "PRIVATE DRAFT CONTENT" not in response.text


@pytest.mark.parametrize("name", ["ambiguous", "insufficient-duration"])
async def test_legitimate_blocked_outcomes_do_not_trigger_correction(name: str) -> None:
    case = CASE_BY_NAME[name]
    provider = ScriptedProvider((fixture_itinerary(case), 1))
    response = await _post(case, provider)
    assert response.status_code == 200
    assert response.json()["itinerary"]["planning_status"] == case.expected
    assert response.json()["validation"]["internal_consistency"] == "not_applicable"
    assert len(provider.calls) == 1


async def test_over_limit_requests_and_automatic_drafts_are_not_shortened() -> None:
    provider = ScriptedProvider()
    response = await _post(CASE_BY_NAME["unsupported-duration"], provider)
    assert response.status_code == 422 and not provider.calls
    assert response.json()["error"]["code"] == "itinerary_duration_unsupported"
    automatic = CASE_BY_NAME["single-city"]
    long_draft = fixture_itinerary(automatic)
    assert long_draft.trip_overview is not None
    long_draft.trip_overview.duration_days = 18
    provider = ScriptedProvider((long_draft, 1))
    response = await _post(automatic, provider)
    assert response.status_code == 422 and len(provider.calls) == 1
    assert response.json()["error"]["code"] == "itinerary_duration_unsupported"


@pytest.mark.parametrize(
    ("days", "tokens", "attempt", "deadline"),
    [
        (3, 4096, 60, 75),
        (5, 8192, 90, 120),
        (10, 16384, 135, 180),
    ],
)
async def test_profile_reaches_provider(
    days: int,
    tokens: int,
    attempt: int,
    deadline: int,
) -> None:
    original = CASE_BY_NAME["single-city"]
    inputs = original.inputs.model_copy(update={"trip_duration_days": days})
    case = EvaluationCase(original.name, inputs, original.places, original.expected, False)
    provider = ScriptedProvider((fixture_itinerary(case), 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    options = provider.calls[0][1]
    assert options is not None
    assert (options.max_output_tokens, options.attempt_timeout_seconds) == (tokens, attempt)
    assert deadline - 1 <= options.overall_timeout_seconds <= deadline


async def test_generation_deadline_also_cancels_correction(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    case = CASE_BY_NAME["single-city"]
    draft = fixture_itinerary(case)
    assert draft.trip_overview is not None
    draft.trip_overview.traveller_count = 3
    correction_started = False
    cancelled = False

    class SlowCorrection(ScriptedProvider):
        async def generate_structured[T: BaseModel](
            self,
            *,
            system_instruction: str,
            user_input: str | BaseModel,
            response_schema: type[T],
            options: GenerationOptions | None = None,
        ) -> GenerationResult[T]:
            nonlocal correction_started, cancelled
            if self.calls:
                correction_started = True
                try:
                    await asyncio.Event().wait()
                finally:
                    cancelled = True
            return await super().generate_structured(
                system_instruction=system_instruction,
                user_input=user_input,
                response_schema=response_schema,
                options=options,
            )

    monkeypatch.setattr(
        "app.itinerary.service.recommend_generation_profile",
        lambda _days: ItineraryGenerationProfile(4096, 1, 0.15),
    )
    provider = SlowCorrection((draft, 1))
    with pytest.raises(ItineraryGenerationError) as raised:
        await ItineraryGenerationService(provider).generate(case.inputs, request_id="deadline")
    assert raised.value.code == "itinerary_timeout"
    assert "itinerary correction" in str(raised.value)
    assert correction_started and cancelled
    event = json.loads(caplog.records[-1].message)
    assert event["stage"] == "itinerary correction"
    assert event["correction_count"] == 1
    assert event["request_id"] == "deadline"


def test_independent_validator_catches_dates_duration_numbering_and_refs() -> None:
    case = CASE_BY_NAME["fixed-dates"]
    plan = fixture_itinerary(case)
    assert plan.trip_overview is not None
    plan.trip_overview.duration_days = 6
    plan.days[0].date = date(2027, 4, 9)
    plan.days[1].day_number = 3
    plan.days[0].activities[1].destination_id = "unknown"
    assert {
        "requested_duration",
        "day_count",
        "date_range",
        "daily_date",
        "day_number",
        "destination_reference",
        "mandatory_visit_missing",
    } <= _validate(case, plan)


def test_geographic_qualifier_mismatch_and_city_coverage_are_detected() -> None:
    case = CASE_BY_NAME["mixed-destinations"]
    plan = fixture_itinerary(case)
    plan.destinations[0].recognized_name = "Somewhere else"
    plan.destinations.pop()
    assert {"destination_label_unresolved", "requested_destination_missing"} <= _validate(
        case, plan
    )


def test_routes_require_round_trip_return_and_one_way_endpoint() -> None:
    case = CASE_BY_NAME["mandatory-attraction"]
    plan = fixture_itinerary(case)
    plan.days[-1].activities.pop()
    assert "return_leg_missing" in _validate(case, plan)
    case = CASE_BY_NAME["one-way"]
    plan = fixture_itinerary(case)
    assert plan.trip_overview is not None
    plan.trip_overview.ending_location = "Ahmedabad"
    assert {"route_anchor", "route_endpoint"} <= _validate(case, plan)


def test_overlaps_even_when_sightseeing_and_transport_use_different_types() -> None:
    case = CASE_BY_NAME["mandatory-attraction"]
    plan = fixture_itinerary(case)
    visit = plan.days[0].activities[1]
    visit.estimated_start_time = "09:30"
    visit.estimated_end_time = "11:00"
    assert "activity_overlap" in _validate(case, plan)


def test_cross_zone_overnight_travel_uses_offsets_and_checks_the_next_day() -> None:
    case = CASE_BY_NAME["overnight"]
    plan = fixture_itinerary(case)
    leg = plan.days[0].activities[0]
    leg.timing = ActivityTiming(
        end_day_offset=1,
        start_utc_offset_minutes=330,
        end_utc_offset_minutes=120,
    )
    leg.estimated_duration_minutes = 690
    assert not _validate(case, plan)
    next_visit = plan.days[1].activities[0]
    next_visit.estimated_start_time = "05:30"
    next_visit.estimated_end_time = "07:00"
    assert "activity_overlap" in _validate(case, plan)


def test_lodging_image_hints_and_confirmation_claims_are_checked() -> None:
    case = CASE_BY_NAME["mandatory-attraction"]
    inputs = case.inputs.model_copy(update={"accommodation": "hostel"})
    case = EvaluationCase(case.name, inputs, case.places, case.expected, False)
    plan = fixture_itinerary(case)
    plan.destinations[0].image_search = None
    plan.days[0].accommodation = AccommodationPlan(
        preference="luxury",
        area="Jaipur",
        requirements=["Booking confirmed."],
    )
    assert {"accommodation_preference", "image_hint_missing", "booking_claim"} <= _validate(
        case, plan
    )


def test_objective_night_restriction_and_unverified_free_text() -> None:
    case = CASE_BY_NAME["overnight"]
    inputs = case.inputs.model_copy(
        update={
            "avoid_preferences": ["night travel"],
            "special_instructions": "Find quiet restaurants.",
        }
    )
    case = EvaluationCase(case.name, inputs, case.places, case.expected, False)
    assert {"night_travel", "preference_verification_limited"} <= _validate(
        case, fixture_itinerary(case)
    )


def test_night_driving_restriction_does_not_prohibit_an_overnight_train() -> None:
    original = CASE_BY_NAME["overnight"]
    case = EvaluationCase(
        original.name,
        original.inputs.model_copy(update={"avoid_preferences": ["night driving"]}),
        original.places,
        original.expected,
        False,
    )
    assert "night_travel" not in _validate(case, fixture_itinerary(case))


def test_explicit_order_and_driving_cap_are_checked() -> None:
    original = CASE_BY_NAME["same-city-attractions"]
    case = EvaluationCase(
        original.name,
        original.inputs.model_copy(
            update={
                "destinations": list(reversed(original.inputs.destinations)),
                "special_instructions": "Keep the listed order. Limit daily driving to 1 hour.",
            }
        ),
        original.places,
        original.expected,
        False,
    )
    plan = fixture_itinerary(original)
    plan.days[0].activities[0].name = "Drive to Jaipur"
    assert {"destination_order", "daily_driving_limit"} <= _validate(case, plan)


@pytest.mark.parametrize(
    ("provider_response", "status", "code"),
    [
        (None, 503, "ai_not_configured"),
        ({"error": {"message": "private-upstream-error"}}, 503, "ai_unavailable"),
        (
            {
                "candidates": [
                    {"finishReason": "STOP", "content": {"parts": [{"text": "{invalid"}]}}
                ]
            },
            502,
            "ai_invalid_output",
        ),
        ({"promptFeedback": {"blockReason": "SAFETY"}}, 422, "ai_blocked_output"),
        (
            {
                "candidates": [
                    {"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "{}"}]}}
                ]
            },
            502,
            "ai_truncated_output",
        ),
        (
            {
                "candidates": [
                    {"finishReason": "STOP", "content": {"parts": [{"text": '{"budget": 10}'}]}}
                ]
            },
            502,
            "ai_invalid_output",
        ),
    ],
)
async def test_real_sdk_boundary_failures_are_sanitized(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    provider_response: dict[str, object] | None,
    status: int,
    code: str,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "phase-five-private-key" if provider_response else " ")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setattr("app.ai.gemini.uniform", lambda *_: 0)
    caplog.set_level(logging.INFO, logger="smart_itinerary")
    calls: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert provider_response is not None
        body = json.loads(request.content)
        assert body["generationConfig"]["maxOutputTokens"] == 16384
        return httpx.Response(503 if "error" in provider_response else 200, json=provider_response)

    base = CASE_BY_NAME["single-city"]
    inputs = base.inputs.model_copy(update={"special_instructions": "private-travel-instructions"})
    case = EvaluationCase(base.name, inputs, base.places, base.expected, False)
    provider = GeminiProvider(Settings(_env_file=None))
    provider._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    try:
        response = await _post(case, provider)
    finally:
        await provider.aclose()
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert len(calls) == (
        0 if provider_response is None else 2 if "error" in provider_response else 1
    )
    for value in (
        "private-travel-instructions",
        "phase-five-private-key",
        "private-upstream-error",
    ):
        assert value not in response.text + caplog.text


async def test_endpoint_reuses_field_level_input_validation() -> None:
    app = create_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            PATH,
            json={
                "starting_location": "Ahmedabad",
                "destinations": ["Jaipur"],
                "traveller_count": 0,
            },
        )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert response.json()["issues"][0]["field"] == ["traveller_count"]


async def test_provider_failure_during_correction_surfaces_provider_code() -> None:
    case = CASE_BY_NAME["single-city"]
    wrong = fixture_itinerary(case)
    assert wrong.trip_overview is not None
    wrong.trip_overview.traveller_count = 9
    error = AIProviderError(Failure.BLOCKED)
    error.attempts = 1
    provider = ScriptedProvider((wrong, 1), error)
    response = await _post(case, provider)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "ai_blocked_output"
    assert response.json()["generation"]["provider_attempt_count"] == 2


def _mixed_provenance_case() -> EvaluationCase:
    base = CASE_BY_NAME["mixed-destinations"]
    inputs = base.inputs.model_copy(
        update={
            "avoid_preferences": ["Night travel"],
            "special_instructions": (
                "Include famous historical attractions and sufficient rest periods."
            ),
        }
    )
    return EvaluationCase(base.name, inputs, base.places, base.expected, base.live)


def _extra_stop(name: str, kind: str, *, incorrect: bool) -> Destination:
    return Destination.model_validate(
        {
            "destination_id": "extra-" + name.split()[0].lower(),
            "original_destination": name if incorrect else None,
            "recognized_name": name,
            "destination_type": kind,
            "city": "Udaipur" if kind == "city" else "Jaipur",
            "region": "Rajasthan",
            "country": "India",
            "source": "requested" if incorrect else "discovered",
            "mandatory": incorrect,
            "associated_attraction_ids": ["dest-2"] if kind == "city" else [],
            "uncertainty": None,
            "image_search": None,
        }
    )


@pytest.mark.parametrize(("name", "kind"), [("Udaipur", "city"), ("Hawa Mahal", "attraction")])
async def test_mixed_live_failure_reproduces_and_repairs_without_ai_correction(
    name: str,
    kind: str,
) -> None:
    case = _mixed_provenance_case()
    draft = fixture_itinerary(case)
    draft.destinations.append(_extra_stop(name, kind, incorrect=True))
    draft.destinations.append(_extra_stop("Amer Fort", "attraction", incorrect=False))
    requirements = normalize_requirements(case.inputs).normalized_requirements
    previous = validate_itinerary(draft, requirements)
    assert previous.metrics.covered_destinations == 3
    assert [issue.code for issue in previous.errors] == ["unexpected_requested_destination"]
    assert previous.errors[0].destination_id == draft.destinations[3].destination_id
    assert previous.errors[0].path == ["destinations", 3, "source"]

    provider = ScriptedProvider((draft, 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["generation"]["correction_count"] == 0
    assert result["validation"]["provenance_repairs"] == 1
    assert result["validation"]["metrics"]["scheduled_mandatory_attractions"] == 1
    places = result["itinerary"]["destinations"]
    assert [d["request_ref"] for d in places] == ["req-1", "req-2", "req-3", None, None]
    assert places[3]["source"] == "discovered" and not places[3]["mandatory"]
    assert places[3]["original_destination"] is None
    assert len(provider.calls) == 1
    assert isinstance(provider.calls[0][0], str)
    assert json.loads(provider.calls[0][0])["destination_requests"] == {
        "req-1": "Jaipur",
        "req-2": "Lake Pichola",
        "req-3": "Jodhpur",
    }


def test_original_labels_and_geographic_qualifiers_remain_authoritative() -> None:
    case = CASE_BY_NAME["mixed-destinations"]
    draft = fixture_itinerary(case)
    city = draft.destinations[0]
    city.request_ref = "req-1"
    city.original_destination = city.recognized_name = "Jaipur, Rajasthan"
    repaired, count = reconcile_provenance(draft, case.inputs.destinations)
    assert count == 1
    assert repaired.destinations[0].original_destination == "Jaipur"
    assert repaired.destinations[0].recognized_name == "Jaipur, Rajasthan"
    assert not _validate(case, repaired)

    wrong = case.inputs.model_copy(
        update={"destinations": ["Jaipur, Gujarat", "Lake Pichola", "Jodhpur"]}
    )
    qualified = EvaluationCase(case.name, wrong, case.places, case.expected, case.live)
    repaired, _ = reconcile_provenance(draft, wrong.destinations)
    assert "invalid_requested_reference" in _validate(qualified, repaired)


@pytest.mark.parametrize(
    ("replacement", "code"),
    [
        ("req-2", "duplicate_requested_reference"),
        ("req-99", "invalid_requested_reference"),
    ],
)
def test_conflicting_or_invented_references_are_not_reconciled(
    replacement: str,
    code: str,
) -> None:
    case = CASE_BY_NAME["mixed-destinations"]
    draft = fixture_itinerary(case)
    draft.destinations[1].request_ref = "req-2"
    draft.destinations[2].request_ref = replacement
    repaired, changes = reconcile_provenance(draft, case.inputs.destinations)
    assert changes == 0 and repaired.destinations[2].request_ref == replacement
    assert code in _validate(case, repaired)


def test_unresolved_alias_and_unknown_place_are_not_silently_demoted() -> None:
    case = CASE_BY_NAME["mixed-destinations"]
    draft = fixture_itinerary(case)
    draft.destinations[1].recognized_name = "Pichola Waterfront"
    draft.destinations.append(_extra_stop("Jaipur, Rajasthan", "city", incorrect=True))
    repaired, changes = reconcile_provenance(draft, case.inputs.destinations)
    assert changes == 0
    assert {"destination_label_unresolved", "unexpected_requested_destination"} <= _validate(
        case, repaired
    )


def test_metadata_repair_does_not_upgrade_an_optional_visit() -> None:
    case = CASE_BY_NAME["mixed-destinations"]
    draft = fixture_itinerary(case)
    attraction = draft.destinations[1]
    attraction.request_ref = "req-2"
    attraction.original_destination = None
    attraction.source = "discovered"
    attraction.mandatory = False
    visit = next(
        activity for activity in draft.days[1].activities if activity.activity_type == "sightseeing"
    )
    visit.mandatory = False
    assert "requested_destination_downgraded" in _validate(case, draft)
    repaired, changes = reconcile_provenance(draft, case.inputs.destinations)
    assert changes == 1 and repaired.destinations[1].mandatory
    assert "mandatory_visit_missing" in _validate(case, repaired)


async def test_provenance_is_reconciled_again_after_correction() -> None:
    case = CASE_BY_NAME["mixed-destinations"]
    wrong = fixture_itinerary(case)
    assert wrong.trip_overview is not None
    wrong.trip_overview.traveller_count = 3
    corrected = fixture_itinerary(case)
    corrected.destinations.append(_extra_stop("Udaipur", "city", incorrect=True))
    provider = ScriptedProvider((wrong, 1), (corrected, 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    assert response.json()["generation"]["correction_count"] == 1
    assert response.json()["validation"]["provenance_repairs"] == 1


async def test_reported_nine_day_quality_pattern_warns_without_regeneration() -> None:
    case = CASE_BY_NAME["mixed-quality-baseline"]
    plan = fixture_itinerary(case)
    provider = ScriptedProvider((plan, 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    data = response.json()
    review = data["validation"]["quality"]
    assert review["duration_days"] == 9
    assert review["distinct_sightseeing_attractions"] == 4
    assert review["scheduled_discoveries"] == 3
    assert review["longest_identified_drive_minutes"] == 600
    assert review["normalized_optional_sightseeing"] == 3
    assert [
        w["day_number"] for w in review["warnings"] if w["code"] == "rest_day_without_reason"
    ] == [6, 7]
    assert {w["code"] for w in review["warnings"]} >= {
        "long_drive",
        "local_transfer_implicit",
        "rest_opportunity_missing",
        "meal_opportunity_missing",
    }
    visits = [
        a
        for day in data["itinerary"]["days"]
        for a in day["activities"]
        if a["activity_type"] == "sightseeing"
    ]
    assert [a["destination_id"] for a in visits if a["mandatory"]] == ["dest-2"]
    assert data["generation"]["correction_count"] == 0 and len(provider.calls) == 1


def test_requested_or_justified_rest_days_are_not_flagged() -> None:
    case = CASE_BY_NAME["mixed-quality-baseline"]
    plan = fixture_itinerary(case)
    plan.days[5].warnings = ["Allow recovery after strenuous travel."]
    requirements = normalize_requirements(case.inputs).normalized_requirements
    review = review_quality(plan, requirements, 0)
    assert [w.day_number for w in review.warnings if w.code == "rest_day_without_reason"] == [7]
    requirements.special_instructions = "Include two complete rest days."
    review = review_quality(plan, requirements, 0)
    assert not any(w.code == "rest_day_without_reason" for w in review.warnings)


def test_explicit_meals_breaks_and_transfers_have_visible_quality_signals() -> None:
    case = CASE_BY_NAME["mandatory-attraction"]
    plan = fixture_itinerary(case)
    day = plan.days[0]
    day.activities[0].description = "Includes a local transfer by shuttle."
    day.activities.extend(
        [
            Activity(
                activity_id="meal",
                activity_type="meal",
                name="Lunch",
                description="Allow lunch.",
                location="Jaipur",
                estimated_start_time="12:30",
                estimated_end_time="13:15",
                estimated_duration_minutes=45,
                mandatory=False,
                destination_id=None,
                assumptions=[],
            ),
            Activity(
                activity_id="rest",
                activity_type="rest",
                name="Break",
                description="Seated break.",
                location="Jaipur",
                estimated_start_time="13:30",
                estimated_end_time="14:00",
                estimated_duration_minutes=30,
                mandatory=False,
                destination_id=None,
                assumptions=[],
            ),
        ]
    )
    requirements = normalize_requirements(case.inputs).normalized_requirements
    review = review_quality(plan, requirements, 0)
    assert (review.meal_opportunities, review.rest_opportunities, review.local_transport_days) == (
        1,
        2,
        1,
    )
    assert not any(w.code == "local_transfer_implicit" for w in review.warnings)
    assert review.distinct_sightseeing_attractions == 1


async def test_quality_flags_do_not_override_night_travel_constraints() -> None:
    case = CASE_BY_NAME["mixed-quality-baseline"]
    plan = fixture_itinerary(case)
    leg = plan.days[0].activities[0]
    leg.estimated_start_time = "05:30"
    leg.estimated_end_time = "15:30"
    provider = ScriptedProvider((plan, 1), (plan, 1))
    response = await _post(case, provider)
    assert response.status_code == 502
    assert "night_travel" in {i["code"] for i in response.json()["validation"]["issues"]}


def _structured_fixture() -> dict[str, Any]:
    return dict(json.loads(fixture_itinerary(CASE_BY_NAME["single-city"]).model_dump_json()))


def _candidate(text: str) -> dict[str, Any]:
    return {
        "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": text}]}}],
        "usageMetadata": {
            "promptTokenCount": 10,
            "candidatesTokenCount": 20,
            "totalTokenCount": 30,
        },
    }


@pytest.mark.parametrize(
    ("field", "value", "error_type"),
    [
        ("accommodation", "private-nested-value", "model_type"),
        ("day_type", "private-enum-value", "literal_error"),
        ("day_number", "1", "int_type"),
    ],
)
def test_output_diagnostics_identify_nested_schema_failures(
    field: str,
    value: object,
    error_type: str,
) -> None:
    data = _structured_fixture()
    data["days"][0][field] = value
    response = GenerateContentResponse.model_validate(_candidate(json.dumps(data)))
    with pytest.raises(AIProviderError) as raised:
        parse_output(response, ItineraryResult)
    diagnostics = raised.value.diagnostics
    assert diagnostics is not None and diagnostics.category == "schema_validation"
    assert [(issue.path, issue.error_type) for issue in diagnostics.issues] == [
        (["days", 0, field], error_type),
    ]
    assert "private-" not in diagnostics.model_dump_json()


def test_output_diagnostics_redact_unknown_keys_and_locate_malformed_json() -> None:
    data = _structured_fixture()
    data["days"][0]["private-echoed-key"] = "private-value"
    response = GenerateContentResponse.model_validate(_candidate(json.dumps(data)))
    with pytest.raises(AIProviderError) as raised:
        parse_output(response, ItineraryResult)
    diagnostics = raised.value.diagnostics
    assert diagnostics is not None and not diagnostics.can_correct
    assert diagnostics.issues[0].path == ["days", 0]
    assert diagnostics.issues[0].error_type == "extra_forbidden"
    assert "private-" not in diagnostics.model_dump_json()

    response = GenerateContentResponse.model_validate(_candidate('{\n "private-echoed-key": }'))
    with pytest.raises(AIProviderError) as malformed:
        parse_output(response, ItineraryResult)
    diagnostics = malformed.value.diagnostics
    assert diagnostics is not None and diagnostics.category == "json_syntax"
    assert diagnostics.line == 2 and diagnostics.column is not None
    assert not diagnostics.can_correct
    assert "private-" not in diagnostics.model_dump_json()


def test_normalization_only_unwraps_json_and_trims_server_reference() -> None:
    data = _structured_fixture()
    data["destinations"][0]["request_ref"] = "  req-1  "
    data["trip_title"] = "  Preserve this text  "
    fence = chr(96) * 3
    fenced = f"{fence}json\n{json.dumps(data)}\n{fence}"
    result = parse_output(
        GenerateContentResponse.model_validate(_candidate(fenced)), ItineraryResult
    )
    assert result.destinations[0].request_ref == "req-1"
    assert result.trip_title == "  Preserve this text  "
    with pytest.raises(AIProviderError):
        parse_output(
            GenerateContentResponse.model_validate(_candidate(fenced + " trailing prose")),
            ItineraryResult,
        )


def test_model_level_reference_error_reports_the_specific_activity_field() -> None:
    data = _structured_fixture()
    data["days"][0]["activities"][0]["destination_id"] = "private-unlisted-reference"
    response = GenerateContentResponse.model_validate(_candidate(json.dumps(data)))
    with pytest.raises(AIProviderError) as raised:
        parse_output(response, ItineraryResult)
    diagnostics = raised.value.diagnostics
    assert diagnostics is not None and diagnostics.can_correct
    assert diagnostics.issues[0].path == ["days", 0, "activities", 0, "destination_id"]
    assert diagnostics.issues[0].error_type == "itinerary_destination_reference"
    assert "private-unlisted-reference" not in diagnostics.model_dump_json()


def _sdk_script(
    monkeypatch: pytest.MonkeyPatch,
    *replies: tuple[int, dict[str, Any]],
) -> tuple[GeminiProvider, list[dict[str, Any]]]:
    monkeypatch.setenv("GEMINI_API_KEY", "private-fixture-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setattr("app.ai.gemini.uniform", lambda *_: 0)
    remaining = deque(replies)
    calls: list[dict[str, Any]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content))
        if not remaining:
            pytest.fail("Unexpected additional provider attempt")
        status, body = remaining.popleft()
        return httpx.Response(status, json=body)

    provider = GeminiProvider(Settings(_env_file=None))
    provider._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    return provider, calls


async def test_schema_correction_uses_the_remaining_shared_attempts(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    original = _structured_fixture()
    bad = _structured_fixture()
    del bad["days"][0]["accommodation"]
    bad["trip_title"] = "private-model-output"
    provider, calls = _sdk_script(
        monkeypatch,
        (503, {"error": {"message": "temporary"}}),
        (200, _candidate(json.dumps(bad))),
        (200, _candidate(json.dumps(original))),
    )
    caplog.set_level(logging.INFO, logger="smart_itinerary")
    try:
        response = await _post(CASE_BY_NAME["single-city"], provider)
    finally:
        await provider.aclose()
    assert response.status_code == 200, response.text
    generation = response.json()["generation"]
    assert generation["provider_attempt_count"] == len(calls) == 3
    assert generation["correction_count"] == 1
    assert generation["token_usage"]["total_tokens"] == 60
    diagnostics = generation["structured_output_failures"][0]
    assert diagnostics["issues"][0]["path"] == ["days", 0, "accommodation"]
    assert diagnostics["issues"][0]["error_type"] == "missing"
    correction = calls[2]["contents"][0]["parts"][0]["text"]
    assert json.loads(correction)["schema_issues"] == diagnostics["issues"]
    assert "private-model-output" not in correction + response.text + caplog.text
    assert "private-fixture-key" not in response.text + caplog.text
    assert response.json()["validation"]["quality"] is not None


@pytest.mark.parametrize("first_is_schema", [True, False])
async def test_schema_and_itinerary_corrections_share_one_slot(
    monkeypatch: pytest.MonkeyPatch,
    first_is_schema: bool,
) -> None:
    missing = _structured_fixture()
    del missing["trip_title"]
    wrong_count = _structured_fixture()
    wrong_count["trip_overview"]["traveller_count"] += 1
    drafts = (missing, wrong_count) if first_is_schema else (wrong_count, missing)
    provider, calls = _sdk_script(
        monkeypatch,
        *((200, _candidate(json.dumps(draft))) for draft in drafts),
    )
    try:
        response = await _post(CASE_BY_NAME["single-city"], provider)
    finally:
        await provider.aclose()
    assert response.status_code == 502 and len(calls) == 2
    body = response.json()
    expected = "itinerary_validation_failed" if first_is_schema else "ai_invalid_output"
    assert body["error"]["code"] == expected
    assert body["generation"]["correction_count"] == 1
    assert body["generation"]["structured_output_failures"][0]["issues"][0]["path"] == [
        "trip_title"
    ]


async def test_failed_schema_correction_reports_both_diagnostics_in_evaluation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bad = _structured_fixture()
    del bad["trip_title"]
    provider, calls = _sdk_script(
        monkeypatch,
        (200, _candidate(json.dumps(bad))),
        (200, _candidate('{"partial":')),
    )
    try:
        report = await evaluate_case(CASE_BY_NAME["single-city"], provider, live=False)
    finally:
        await provider.aclose()
    assert len(calls) == 2 and report["outcome"] == "ai_invalid_output"
    assert report["schema_valid"] is False and report["correction_count"] == 1
    diagnostics = report["structured_output_failures"]
    assert isinstance(diagnostics, list)
    assert [item["category"] for item in diagnostics] == ["schema_validation", "json_syntax"]


def _mixed_metadata_fixture() -> dict[str, Any]:
    return dict(
        json.loads(fixture_itinerary(CASE_BY_NAME["mixed-quality-baseline"]).model_dump_json())
    )


def _city_image() -> dict[str, str]:
    return {
        "attraction_name": "Jaipur",
        "city": "Jaipur",
        "region": "Rajasthan",
        "country": "India",
        "query": "Jaipur Rajasthan India",
    }


@pytest.mark.parametrize("error_type", ["itinerary_destination_source", "itinerary_image_hint"])
def test_strict_parser_reproduces_previous_metadata_failures(error_type: str) -> None:
    payload = _mixed_metadata_fixture()
    city = payload["destinations"][0]
    if error_type == "itinerary_destination_source":
        city["source"] = "discovered"
    else:
        city["image_search"] = _city_image()
    response = GenerateContentResponse.model_validate(_candidate(json.dumps(payload)))
    with pytest.raises(AIProviderError) as raised:
        parse_output(response, ItineraryResult)
    diagnostics = raised.value.diagnostics
    assert diagnostics is not None
    assert diagnostics.issues[0].error_type == error_type
    assert diagnostics.issues[0].path[:2] == ["destinations", 0]


async def test_gemini_repairs_both_metadata_failures_and_builds_canonical_hints(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = _mixed_metadata_fixture()
    city, lake = payload["destinations"][:2]
    city.update(source="discovered", image_search=_city_image())
    lake["image_search"] = {"query": "https://invalid.example/image.png"}
    provider, calls = _sdk_script(monkeypatch, (200, _candidate(json.dumps(payload))))
    try:
        response = await _post(CASE_BY_NAME["mixed-quality-baseline"], provider)
    finally:
        await provider.aclose()
    assert response.status_code == 200, response.text
    result = response.json()
    assert len(calls) == result["generation"]["provider_attempt_count"] == 1
    assert result["generation"]["correction_count"] == 0
    assert result["generation"]["structured_output_failures"] == []
    assert result["validation"]["provenance_repairs"] == 1
    assert result["validation"]["image_hint_repairs"] >= 2
    assert result["validation"]["metrics"]["scheduled_mandatory_attractions"] == 1
    assert result["validation"]["quality"]["normalized_optional_sightseeing"] == 3
    city, lake = result["itinerary"]["destinations"][:2]
    assert (
        city["request_ref"],
        city["original_destination"],
        city["source"],
        city["image_search"],
    ) == (
        "req-1",
        "Jaipur",
        "requested",
        None,
    )
    assert (
        lake["mandatory"]
        and lake["image_search"]["query"] == "Lake Pichola Udaipur Rajasthan India"
    )


@pytest.mark.parametrize(
    ("change", "expected_code"),
    [
        ("contradictory_reference", "invalid_requested_reference"),
        ("different_identity", "destination_label_unresolved"),
        ("disputed_city_identity", "destination_label_unresolved"),
        ("optional_requested_visit", "mandatory_visit_missing"),
    ],
)
async def test_metadata_repair_never_accepts_genuine_itinerary_errors(
    monkeypatch: pytest.MonkeyPatch,
    change: str,
    expected_code: str,
) -> None:
    payload = _mixed_metadata_fixture()
    city = payload["destinations"][0]
    if change == "contradictory_reference":
        city["request_ref"] = "req-2"
    elif change == "different_identity":
        city["recognized_name"] = "New Delhi"
    elif change == "disputed_city_identity":
        city["city"] = "New Delhi"
    else:
        lake = payload["destinations"][1]
        lake.update(source="discovered", mandatory=False)
        for day in payload["days"]:
            for activity in day["activities"]:
                if activity["destination_id"] == lake["destination_id"]:
                    activity["mandatory"] = False
    answer = (200, _candidate(json.dumps(payload)))
    provider, calls = _sdk_script(monkeypatch, answer, answer)
    try:
        response = await _post(CASE_BY_NAME["mixed-quality-baseline"], provider)
    finally:
        await provider.aclose()
    assert response.status_code == 502 and len(calls) == 2
    result = response.json()
    assert result["error"]["code"] == "itinerary_validation_failed"
    assert expected_code in {issue["code"] for issue in result["validation"]["issues"]}


def test_preparation_keeps_ambiguous_matches_and_unknown_metadata_fields_visible() -> None:
    from app.itinerary.metadata import MetadataPreparation

    payload = _mixed_metadata_fixture()
    city = payload["destinations"][0]
    city.update(source="discovered", original_destination="JAIPUR", image_search=_city_image())
    prepare = MetadataPreparation(["Jaipur", "jaipur", "Lake Pichola", "Jodhpur"])
    response = GenerateContentResponse.model_validate(_candidate(json.dumps(payload)))
    with pytest.raises(AIProviderError) as raised:
        parse_output(response, ItineraryResult, prepare)
    assert raised.value.diagnostics is not None
    assert raised.value.diagnostics.issues[0].error_type == "itinerary_destination_source"

    payload = _mixed_metadata_fixture()
    payload["destinations"][1]["image_search"]["private-provider-key"] = "private-value"
    prepare = MetadataPreparation(["Jaipur", "Lake Pichola", "Jodhpur"])
    response = GenerateContentResponse.model_validate(_candidate(json.dumps(payload)))
    with pytest.raises(AIProviderError) as raised:
        parse_output(response, ItineraryResult, prepare)
    diagnostics = raised.value.diagnostics
    assert diagnostics is not None and diagnostics.issues[0].error_type == "extra_forbidden"
    assert "private-" not in diagnostics.model_dump_json()


def test_canonical_hint_does_not_invent_missing_geography_or_use_url_fields() -> None:
    from app.itinerary.metadata import MetadataPreparation

    for change in ({"country": None}, {"city": "https://invalid.example/"}, {"region": None}):
        payload = _mixed_metadata_fixture()
        payload["destinations"][1].update(change)
        response = GenerateContentResponse.model_validate(_candidate(json.dumps(payload)))
        prepare = MetadataPreparation(["Jaipur", "Lake Pichola", "Jodhpur"])
        result = parse_output(response, ItineraryResult, prepare)
        hint = result.destinations[1].image_search
        if "region" in change:
            assert hint is not None and hint.region is None
            assert hint.query == "Lake Pichola Udaipur India"
        else:
            assert hint is None


async def test_seven_wrong_sightseeing_links_and_small_rest_overlap_repair_locally() -> None:
    case = CASE_BY_NAME["single-city"]
    draft = fixture_itinerary(case)
    day = draft.days[0]
    for index in range(7):
        name = f"Site-{index}"
        attraction = _extra_stop(name, "attraction", incorrect=False)
        draft.destinations.append(attraction)
        day.activities.append(
            day.activities[1].model_copy(
                update={
                    "name": f"Visit {name}",
                    "activity_type": "sightseeing",
                    "location": "Jaipur",
                    "estimated_start_time": f"12:{index * 5:02}",
                    "estimated_end_time": f"12:{index * 5 + 5:02}",
                    "estimated_duration_minutes": 5,
                    "mandatory": False,
                }
            )
        )
    for name, start, end in [("Rest", "12:34", "12:44"), ("Lunch", "12:50", "13:00")]:
        day.activities.append(
            day.activities[1].model_copy(
                update={
                    "name": name,
                    "activity_type": "rest" if name == "Rest" else "meal",
                    "location": "Jaipur",
                    "destination_id": None,
                    "mandatory": False,
                    "estimated_start_time": start,
                    "estimated_end_time": end,
                    "estimated_duration_minutes": 10,
                }
            )
        )
    draft = ItineraryResult.model_validate_json(draft.model_dump_json(), strict=True)
    requirements = normalize_requirements(case.inputs).normalized_requirements
    errors = [issue.code for issue in validate_itinerary(draft, requirements).errors]
    assert errors.count("sightseeing_reference") == 7 and errors.count("activity_overlap") == 1
    provider = ScriptedProvider((draft, 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    assert len(provider.calls) == 1 and response.json()["generation"]["correction_count"] == 0
    activities = response.json()["itinerary"]["days"][0]["activities"]
    assert activities[-2]["estimated_start_time"] == "12:35"
    assert [a["destination_id"] for a in activities if a["activity_type"] == "sightseeing"] == [
        f"extra-site-{index}" for index in range(7)
    ]
    requirements.special_instructions = "Rest must start at 12:34."
    assert "activity_overlap" in {
        issue.code
        for issue in validate_itinerary(repair_draft(draft, requirements), requirements).errors
    }


def test_ambiguous_sightseeing_identity_keeps_validation_error() -> None:
    case = CASE_BY_NAME["single-city"]
    draft = fixture_itinerary(case)
    extra = _extra_stop("Museum", "attraction", incorrect=False)
    draft.destinations.extend([extra, extra.model_copy(update={"destination_id": "second"})])
    visit = draft.days[0].activities[1]
    visit.name, visit.activity_type, visit.location = "Visit Museum", "sightseeing", "Jaipur"
    requirements = normalize_requirements(case.inputs).normalized_requirements
    repaired = repair_draft(draft, requirements)
    assert repaired.days[0].activities[1].destination_id == visit.destination_id
    assert any(
        issue.code == "sightseeing_reference"
        for issue in validate_itinerary(repaired, requirements).errors
    )


async def test_configured_deadline_reaches_api_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ITINERARY_SHORT_TIMEOUT_SECONDS", "50")
    case = CASE_BY_NAME["mandatory-attraction"]
    case = EvaluationCase(
        case.name,
        case.inputs.model_copy(update={"trip_duration_days": 3}),
        case.places,
        case.expected,
        False,
    )
    provider = ScriptedProvider((fixture_itinerary(case), 1))
    assert (await _post(case, provider)).status_code == 200
    options = provider.calls[0][1]
    assert options is not None
    assert options.attempt_timeout_seconds == 40
    assert 49 < options.overall_timeout_seconds <= 50


async def test_provider_timeout_is_sanitized_in_api_and_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    timeout = AIProviderError(Failure.TIMEOUT)
    timeout.timeout_stage = "provider attempt"
    response = await _post(CASE_BY_NAME["mandatory-attraction"], ScriptedProvider(timeout))
    assert response.status_code == 504
    error = response.json()["error"]
    assert error["code"] == "ai_timeout"
    assert error["message"] == (
        "The AI provider timed out during initial generation (provider attempt)."
    )
    event = next(
        json.loads(record.message)
        for record in caplog.records
        if record.name == "smart_itinerary.itinerary"
    )
    assert event["stage"] == "initial generation"
    assert event["request_id"] == response.headers["X-Request-ID"]


@pytest.mark.parametrize("name", ["mandatory-attraction", "mixed-destinations", "fixed-dates"])
def test_compact_prompt_preserves_normalized_data(name: str) -> None:
    requirements = normalize_requirements(CASE_BY_NAME[name].inputs).normalized_requirements
    prompt = build_generation_prompt(requirements)
    data = json.loads(prompt.user_input)
    legacy = json.dumps(data, ensure_ascii=False)
    assert len(prompt.user_input.encode()) < len(legacy.encode())
    assert json.loads(prompt.user_input) == json.loads(legacy)
    assert prompt.version == "itinerary-v1.5.1"


@pytest.mark.parametrize(("second_start", "warn"), [("13:15", False), ("12:55", True)])
def test_meal_quality_distinguishes_visible_break_from_short_gap(
    second_start: str,
    warn: bool,
) -> None:
    case = CASE_BY_NAME["mandatory-attraction"]
    plan = fixture_itinerary(case)
    day = plan.days[0]
    activity = day.activities[0]
    day.activities = [
        activity.model_copy(
            update={"estimated_start_time": "11:00", "estimated_end_time": "12:40"}
        ),
        activity.model_copy(
            update={"estimated_start_time": second_start, "estimated_end_time": "15:00"}
        ),
    ]
    report = review_quality(plan, normalize_requirements(case.inputs).normalized_requirements, 0)
    missing = any(
        warning.code == "meal_opportunity_missing" and warning.day_number == 1
        for warning in report.warnings
    )
    assert missing is warn


def _jaipur_fort_case(label: str = "Amer Fort, Jaipur, Rajasthan, India") -> EvaluationCase:
    hawa = "Hawa Mahal, Jaipur, Rajasthan, India"
    return EvaluationCase(
        "jaipur-fort",
        TravelRequirementsInput(
            starting_location="Jaipur",
            destinations=[hawa, label],
            traveller_count=2,
            trip_duration_days=2,
        ),
        (Place(hawa, "Jaipur", "attraction"), Place(label, "Jaipur", "attraction")),
        "draft",
        False,
    )


@pytest.mark.parametrize(
    ("label", "recognized", "city", "echo_alias"),
    [
        ("Amer Fort, Jaipur, Rajasthan, India", "Amber Fort", "Jaipur", False),
        ("Amer Fort, Jaipur, Rajasthan, India", "Amber Fort", "Amer", False),
        ("Amber Fort, Jaipur, Rajasthan, India", "Amer Fort", "Jaipur", False),
        (
            "Amer Fort, Jaipur, Rajasthan, India",
            "Amber Palace, Rajasthan, India",
            "Amer, Jaipur",
            True,
        ),
    ],
)
async def test_jaipur_fort_validated_alias_skips_correction(
    monkeypatch: pytest.MonkeyPatch,
    label: str,
    recognized: str,
    city: str,
    echo_alias: bool,
) -> None:
    case = _jaipur_fort_case(label)
    plan = fixture_itinerary(case)
    fort = plan.destinations[1]
    fort.request_ref = "req-2"
    fort.recognized_name = recognized
    fort.city = city
    fort.image_search = None
    if echo_alias:
        fort.original_destination = recognized
    # Deliberately use the requested spelling for the linked activity.
    plan.days[1].activities[0].location = label
    provider, calls = _sdk_script(monkeypatch, (200, _candidate(plan.model_dump_json())))
    try:
        response = await _post(case, provider)
    finally:
        await provider.aclose()
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["generation"]["correction_count"] == 0
    assert len(calls) == 1
    assert result["validation"]["metrics"]["scheduled_mandatory_attractions"] == 2
    assert result["validation"]["metrics"]["covered_destinations"] == 2
    assert result["itinerary"]["destinations"][1]["original_destination"] == label
    assert result["itinerary"]["destinations"][1]["recognized_name"] == recognized


@pytest.mark.parametrize(
    ("recognized", "city", "label", "uncertainty", "code"),
    [
        (
            "Jaigarh Fort",
            "Jaipur",
            "Amer Fort, Jaipur, Rajasthan, India",
            None,
            "destination_label_unresolved",
        ),
        (
            "Amber Fort",
            "Delhi",
            "Amer Fort, Jaipur, Rajasthan, India",
            None,
            "destination_label_unresolved",
        ),
        ("Amber Fort", None, "Amer Fort", None, "destination_label_unresolved"),
        ("Amber Fort", "Jaipur", "Amer Fort, Agra, India", None, "destination_label_unresolved"),
        (
            "Amber Fort",
            "Jaipur",
            "Amer Fort",
            "Conflicting place identities",
            "destination_identity_unresolved",
        ),
        (
            "Amber Fort, Delhi",
            "Jaipur",
            "Amer Fort, Jaipur, Rajasthan, India",
            None,
            "destination_label_unresolved",
        ),
    ],
)
def test_jaipur_reference_does_not_prove_identity(
    recognized: str, city: str | None, label: str, uncertainty: str | None, code: str
) -> None:
    case = _jaipur_fort_case(label)
    plan = fixture_itinerary(case)
    fort = plan.destinations[1]
    fort.request_ref = "req-2"
    fort.recognized_name = recognized
    fort.city = city
    fort.uncertainty = uncertainty
    fort.image_search = None
    report = validate_itinerary(plan, normalize_requirements(case.inputs).normalized_requirements)
    assert code in {issue.code for issue in report.errors}
    assert report.metrics.covered_destinations == 1
    assert report.metrics.scheduled_mandatory_attractions == 1


def test_jaipur_alias_does_not_accept_duplicate_attraction() -> None:
    case = _jaipur_fort_case()
    plan = fixture_itinerary(case)
    fort = plan.destinations[1]
    alias = fort.model_copy(
        update={
            "destination_id": "duplicate",
            "recognized_name": "Amber Palace",
            "city": "Amer, Jaipur",
            "original_destination": None,
            "source": "discovered",
            "mandatory": False,
            "image_search": None,
        }
    )
    plan.destinations.append(alias)
    assert "duplicate_attraction" in _validate(case, plan)


async def test_insufficient_correction_time_does_not_call_provider_again(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    case = _jaipur_fort_case()
    plan = fixture_itinerary(case)
    plan.destinations[1].recognized_name = "Jaigarh Fort"
    plan.destinations[1].image_search = None
    # Use the full profile deadline as the minimum to simulate a depleted correction budget
    # without depending on sleeps, scheduling latency or real provider calls.
    monkeypatch.setattr("app.itinerary.service.MINIMUM_CORRECTION_FRACTION", 1)
    monkeypatch.setattr("app.itinerary.service.MAX_MINIMUM_CORRECTION_SECONDS", 300)
    provider = ScriptedProvider((plan, 2))
    response = await _post(case, provider)
    assert response.status_code == 504
    payload = response.json()
    assert payload["error"]["code"] == "itinerary_timeout"
    assert "time remaining" in payload["error"]["message"]
    assert len(provider.calls) == 1
    assert payload["generation"]["correction_count"] == 0
    assert payload["generation"]["provider_attempt_count"] == 2
    assert payload["validation"]["metrics"]["covered_destinations"] == 1
    assert any(
        json.loads(record.message).get("provider_phase") == "insufficient correction time"
        for record in caplog.records
        if record.name == "smart_itinerary.itinerary"
    )


async def test_failed_generation_emits_sanitized_structured_log_and_resists_log_errors(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    case = _jaipur_fort_case()
    wrong = fixture_itinerary(case)
    assert wrong.trip_overview is not None
    wrong.trip_title = "PRIVATE_DRAFT_TITLE_DO_NOT_LOG"
    wrong.trip_overview.traveller_count = 4
    case_with_secret = replace(
        case,
        inputs=case.inputs.model_copy(
            update={"special_instructions": "SECRET_USER_NOTE_DO_NOT_LOG"}
        ),
    )
    caplog.set_level(logging.INFO, logger="smart_itinerary")
    provider = ScriptedProvider((wrong, 1), (wrong, 1))
    response = await _post(case_with_secret, provider)

    assert response.status_code == 502
    body = response.json()
    request_id = response.headers["X-Request-ID"]
    assert body["error"]["code"] == "itinerary_validation_failed"
    assert body["request_id"] == request_id

    failure_events = [
        json.loads(record.message)
        for record in caplog.records
        if record.name == "smart_itinerary.itinerary"
        and '"itinerary_generation_failed"' in record.message
    ]
    assert len(failure_events) == 1
    event = failure_events[0]
    assert event["request_id"] == request_id
    assert event["route"] == PATH
    assert event["code"] == "itinerary_validation_failed"
    assert event["http_status"] == 502
    assert event["model"] == "stub-model"
    assert event["provider_attempt_count"] == 2
    assert event["correction_count"] == 1
    assert event["correction_state"] == "semantic_correction_still_invalid"
    assert event["token_usage"] == {"input_tokens": 20, "output_tokens": 40, "total_tokens": 60}
    assert event["validation_error_count"] >= 1
    assert any(
        issue["code"] == "traveller_count"
        and issue["area"] == "request"
        and issue["path"] == ["trip_overview", "traveller_count"]
        and issue["auto_correctable"] is True
        for issue in event["validation_issues"]
    )
    assert "SECRET_USER_NOTE_DO_NOT_LOG" not in caplog.text
    assert "PRIVATE_DRAFT_TITLE_DO_NOT_LOG" not in caplog.text

    def broken_log(*_args: object, **_kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("app.api.itineraries.logger.log", broken_log)
    resilient = await _post(case, ScriptedProvider((wrong, 1), (wrong, 1)))
    assert resilient.status_code == 502
    assert resilient.json()["error"]["code"] == "itinerary_validation_failed"


def test_deterministic_activity_duration_repairs_and_timing_safety() -> None:
    case = CASE_BY_NAME["single-city"]
    plan = fixture_itinerary(case)
    requirements = normalize_requirements(case.inputs).normalized_requirements
    plan.days[0].activities[0] = (
        plan.days[0]
        .activities[0]
        .model_copy(
            update={
                "estimated_start_time": "09:00",
                "estimated_end_time": "10:30",
                "estimated_duration_minutes": 60,
            }
        )
    )
    summary = repair_draft_with_telemetry(plan, requirements)
    assert summary.plan.days[0].activities[0].estimated_duration_minutes == 90
    assert any(r.repair_type == "activity_duration" for r in summary.records)
    assert validate_itinerary(summary.plan, requirements).errors == []
    assert repair_draft_with_telemetry(summary.plan, requirements).records == ()

    # Overnight + timezone-aware duration on multi-day transportation
    multi_case = CASE_BY_NAME["mandatory-attraction"]
    multi = fixture_itinerary(multi_case)
    multi_req = normalize_requirements(multi_case.inputs).normalized_requirements
    assert len(multi.days) >= 2
    multi.days[0].activities[-1] = (
        multi.days[0]
        .activities[-1]
        .model_copy(
            update={
                "activity_type": "transportation",
                "estimated_start_time": "22:00",
                "estimated_end_time": "06:00",
                "estimated_duration_minutes": 100,
                "timing": ActivityTiming(
                    end_day_offset=1,
                    start_utc_offset_minutes=330,
                    end_utc_offset_minutes=450,
                ),
            }
        )
    )
    # Ensure UTC-aware elapsed = (24:00 - 22:00) + 06:00 - (450 - 330) = 360 minutes.
    repaired_multi = repair_draft(multi, multi_req)
    assert repaired_multi.days[0].activities[-1].estimated_duration_minutes == 360

    # Ambiguous or invalid timing must NOT be repaired
    ambiguous = fixture_itinerary(multi_case)
    ambiguous.days[0].activities[0] = (
        ambiguous.days[0]
        .activities[0]
        .model_copy(
            update={
                "activity_type": "transportation",
                "estimated_start_time": "22:00",
                "estimated_end_time": "06:00",
                "estimated_duration_minutes": 420,
                "timing": None,
            }
        )
    )
    assert (
        repair_draft(ambiguous, multi_req).days[0].activities[0].estimated_duration_minutes == 420
    )
    invalid_timing = fixture_itinerary(case)
    invalid_timing.days[0].activities[0] = (
        invalid_timing.days[0]
        .activities[0]
        .model_copy(
            update={
                "activity_type": "sightseeing",
                "estimated_start_time": "09:00",
                "estimated_end_time": "10:00",
                "estimated_duration_minutes": 90,
                "timing": ActivityTiming(
                    end_day_offset=1,
                    start_utc_offset_minutes=330,
                    end_utc_offset_minutes=330,
                ),
            }
        )
    )
    assert (
        repair_draft(invalid_timing, requirements).days[0].activities[0].estimated_duration_minutes
        == 90
    )


def test_sightseeing_reference_repairs_aliases_locality_and_rejects_mismatch() -> None:
    case = _jaipur_fort_case()
    plan = fixture_itinerary(case)
    requirements = normalize_requirements(case.inputs).normalized_requirements
    city_dest = Destination(
        destination_id="jaipur-city",
        original_destination=None,
        recognized_name="Jaipur",
        destination_type="city",
        city="Jaipur",
        region="Rajasthan",
        country="India",
        source="discovered",
        mandatory=False,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    plan.destinations.append(city_dest)
    fort_dest = plan.destinations[1]
    assert fort_dest.destination_type == "attraction"

    # Alias + prefix + neighborhood locality + parent city ID repair
    plan.days[1].activities[0] = (
        plan.days[1]
        .activities[0]
        .model_copy(
            update={
                "activity_type": "sightseeing",
                "name": "Morning tour of Amber Palace",
                "location": "Amer Road, Jaipur",
                "destination_id": city_dest.destination_id,
            }
        )
    )
    repaired = repair_draft_with_telemetry(plan, requirements)
    assert repaired.plan.days[1].activities[0].destination_id == fort_dest.destination_id
    assert any(r.repair_type == "sightseeing_reference" for r in repaired.records)
    assert validate_itinerary(repaired.plan, requirements).errors == []

    # Invalid city-to-attraction mismatch must NOT attach to Jaipur fort
    mismatched = fixture_itinerary(case)
    mismatched.destinations.append(
        Destination(
            destination_id="udaipur-city",
            original_destination=None,
            recognized_name="Udaipur",
            destination_type="city",
            city="Udaipur",
            region="Rajasthan",
            country="India",
            source="discovered",
            mandatory=False,
            associated_attraction_ids=[],
            uncertainty=None,
            image_search=None,
        )
    )
    mismatched.days[1].activities[0] = (
        mismatched.days[1]
        .activities[0]
        .model_copy(
            update={
                "activity_type": "sightseeing",
                "name": "Visit Amber Palace",
                "location": "Udaipur, Rajasthan",
                "destination_id": "udaipur-city",
            }
        )
    )
    not_linked = repair_draft(mismatched, requirements)
    assert not_linked.days[1].activities[0].destination_id == "udaipur-city"
    assert any(
        i.code == "sightseeing_reference"
        for i in validate_itinerary(not_linked, requirements).errors
    )

    # Same attraction name in two different cities: disambiguated only when city matches
    multi_city = fixture_itinerary(case)
    multi_city.destinations.extend(
        [
            Destination(
                destination_id="cp-jaipur",
                original_destination=None,
                recognized_name="City Palace",
                destination_type="attraction",
                city="Jaipur",
                region="Rajasthan",
                country="India",
                source="discovered",
                mandatory=False,
                associated_attraction_ids=[],
                uncertainty=None,
                image_search=None,
            ),
            Destination(
                destination_id="cp-udaipur",
                original_destination=None,
                recognized_name="City Palace",
                destination_type="attraction",
                city="Udaipur",
                region="Rajasthan",
                country="India",
                source="discovered",
                mandatory=False,
                associated_attraction_ids=[],
                uncertainty=None,
                image_search=None,
            ),
        ]
    )
    multi_city.days[0].activities.append(
        Activity(
            activity_id="d1-a99",
            activity_type="sightseeing",
            name="Explore City Palace",
            description="Visit palace.",
            location="Old City, Udaipur",
            estimated_start_time="15:00",
            estimated_end_time="16:30",
            estimated_duration_minutes=90,
            mandatory=False,
            destination_id=None,
            assumptions=[],
        )
    )
    disambiguated = repair_draft(multi_city, requirements)
    assert disambiguated.days[0].activities[-1].destination_id == "cp-udaipur"


def test_bookkeeping_repairs_and_existing_valid_cases_unchanged() -> None:
    case = CASE_BY_NAME["fixed-dates"]
    plan = fixture_itinerary(case)
    requirements = normalize_requirements(case.inputs).normalized_requirements
    assert plan.trip_overview is not None

    # Corrupt deterministic bookkeeping: stays, None dates, endpoint alias, activity_id.
    broken = plan.model_copy(
        update={
            "trip_overview": plan.trip_overview.model_copy(
                update={
                    "overnight_stays": 99,
                    "start_date": None,
                    "end_date": None,
                    "starting_location": (
                        f"{requirements.starting_location}, {requirements.starting_location}"
                    ),
                }
            ),
            "days": [
                day.model_copy(
                    update={
                        "date": None,
                        "activities": [
                            act.model_copy(update={"activity_id": f"bad-{idx}"})
                            for idx, act in enumerate(day.activities)
                        ],
                    }
                )
                for day in plan.days
            ],
        }
    )
    summary = repair_draft_with_telemetry(broken, requirements)
    types = {r.repair_type for r in summary.records}
    assert {
        "activity_id",
        "route_anchor",
        "overview_start_date",
        "overview_end_date",
        "daily_date",
        "overnight_count",
    } <= types
    assert validate_itinerary(summary.plan, requirements).errors == []
    assert repair_draft_with_telemetry(summary.plan, requirements).records == ()

    # Contradictory dates must NOT be masked
    contradictory = plan.model_copy(
        update={
            "days": [
                plan.days[0].model_copy(update={"date": date(2030, 1, 1)}),
                *plan.days[1:],
            ]
        }
    )
    repaired_contradictory = repair_draft(contradictory, requirements)
    assert any(
        issue.code == "daily_date"
        for issue in validate_itinerary(repaired_contradictory, requirements).errors
    )

    # All existing valid evaluation fixtures pass with zero unnecessary modifications
    for item in CASES:
        if item.expected != "draft":
            continue
        valid_plan = fixture_itinerary(item)
        req = normalize_requirements(item.inputs).normalized_requirements
        valid_plan, _ = reconcile_provenance(valid_plan, req.destinations)
        res = repair_draft_with_telemetry(valid_plan, req)
        assert res.records == ()
        assert res.plan == valid_plan


async def test_h2_repairs_succeed_without_correction_and_503_after_correction_reported(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Reproduce 71edb046-style repairable draft: wrong activity_duration + city-linked sightseeing
    case = _jaipur_fort_case()
    draft = fixture_itinerary(case)
    city_dest = Destination(
        destination_id="jaipur-city",
        original_destination=None,
        recognized_name="Jaipur",
        destination_type="city",
        city="Jaipur",
        region="Rajasthan",
        country="India",
        source="discovered",
        mandatory=False,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    draft.destinations.append(city_dest)
    draft.days[0].activities[0] = (
        draft.days[0].activities[0].model_copy(update={"estimated_duration_minutes": 999})
    )
    draft.days[1].activities[0] = (
        draft.days[1]
        .activities[0]
        .model_copy(
            update={
                "name": "Morning tour of Amber Palace",
                "location": "Amer, Jaipur",
                "destination_id": city_dest.destination_id,
            }
        )
    )
    caplog.set_level(logging.INFO, logger="smart_itinerary")
    provider = ScriptedProvider((draft, 1))
    ok_res = await _post(
        replace(
            case,
            inputs=case.inputs.model_copy(update={"special_instructions": "PRIVATE_H2_NOTE"}),
        ),
        provider,
    )
    assert ok_res.status_code == 200, ok_res.text
    assert len(provider.calls) == 1
    assert ok_res.json()["generation"]["correction_count"] == 0
    assert any('"itinerary_deterministic_repairs"' in r.message for r in caplog.records)
    assert "PRIVATE_H2_NOTE" not in caplog.text

    # Unrepairable draft followed by 503 ai_unavailable during correction preserves telemetry
    unrepairable = fixture_itinerary(case)
    assert unrepairable.trip_overview is not None
    unrepairable.trip_overview.traveller_count = 9
    unavailable = AIProviderError(
        Failure.UNAVAILABLE, retryable=True, upstream_status=503, failure_kind="upstream_http"
    )
    unavailable.attempts = 2
    unavailable.model = "stub-model"
    fail_provider = ScriptedProvider((unrepairable, 1), unavailable)
    fail_res = await _post(case, fail_provider)
    assert fail_res.status_code == 503
    fail_body = fail_res.json()
    assert fail_body["error"]["code"] == "ai_unavailable"
    assert fail_body["generation"]["provider_attempt_count"] == 3
    assert fail_body["generation"]["correction_count"] == 1


def test_unspecified_connecting_flight_is_rejected() -> None:
    case = CASE_BY_NAME["mixed-quality-baseline"]
    plan = fixture_itinerary(case)
    flight = plan.days[0].activities[0]
    flight.name = "Flight to Kyoto"
    flight.description = "International flight from Jamnagar to Japan."
    flight.assumptions = ["Connecting flights assumed."]
    assert "flight_connection_unspecified" in _validate(case, plan)
    flight.assumptions = ["Proposed connecting flights via Mumbai; availability unverified."]
    assert "flight_connection_unspecified" not in _validate(case, plan)


def test_short_sightseeing_day_is_reported() -> None:
    case = CASE_BY_NAME["mandatory-attraction"]
    plan = fixture_itinerary(case)
    day = plan.days[0]
    day.day_type = "sightseeing"
    day.warnings = []
    requirements = normalize_requirements(case.inputs).normalized_requirements
    requirements.special_instructions = None
    requirements.avoid_preferences = []
    review = review_quality(plan, requirements, 0)
    assert any(w.code == "short_sightseeing_day" for w in review.warnings)
    day.warnings = ["Early afternoon departure required."]
    assert not any(
        w.code == "short_sightseeing_day" for w in review_quality(plan, requirements, 0).warnings
    )


def test_country_request_is_covered_by_scheduled_attraction_geography() -> None:
    case = CASE_BY_NAME["mandatory-attraction"]
    plan = fixture_itinerary(case)
    attraction = plan.destinations[0]
    attraction.source = "discovered"
    attraction.original_destination = None
    attraction.mandatory = False
    plan.destinations.append(
        Destination(
            destination_id="country",
            original_destination="India",
            recognized_name="India",
            destination_type="region",
            city=None,
            region=None,
            country="India",
            source="requested",
            mandatory=True,
            associated_attraction_ids=[attraction.destination_id],
            uncertainty=None,
            image_search=None,
        )
    )
    requirements = normalize_requirements(case.inputs).normalized_requirements
    requirements.destinations = ["India"]
    for day in plan.days:
        for activity in day.activities:
            if activity.activity_type == "sightseeing":
                activity.mandatory = False
                activity.location = attraction.recognized_name or activity.location
    report = validate_itinerary(plan, requirements)
    assert report.metrics.covered_destinations == 1
    assert not any(issue.code == "required_stop_unscheduled" for issue in report.issues)


def test_country_parent_can_link_attraction_in_its_prefecture() -> None:
    case = CASE_BY_NAME["single-city"]
    plan = fixture_itinerary(case)
    parent = plan.destinations[0]
    parent.recognized_name = "Japan"
    parent.destination_type = "region"
    parent.city = None
    parent.region = None
    parent.country = "Japan"
    attraction = Destination(
        destination_id="temple",
        original_destination=None,
        recognized_name="Kiyomizu-dera",
        destination_type="attraction",
        city="Kyoto",
        region="Kyoto Prefecture",
        country="Japan",
        source="discovered",
        mandatory=False,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    plan.destinations.append(attraction)
    activity = plan.days[0].activities[1]
    activity.name = "Visit Kiyomizu-dera"
    activity.location = "Kyoto"
    activity.activity_type = "sightseeing"
    activity.destination_id = parent.destination_id
    requirements = normalize_requirements(case.inputs).normalized_requirements
    repaired = repair_draft(plan, requirements)
    assert repaired.days[0].activities[1].destination_id == attraction.destination_id
    attraction.country = "China"
    assert (
        repair_draft(plan, requirements).days[0].activities[1].destination_id
        == parent.destination_id
    )


async def test_arrival_day_conflicts_and_transit_lodging_repaired_together() -> None:
    case = CASE_BY_NAME["overnight"]
    plan = fixture_itinerary(case)
    departure, arrival = plan.days
    leg = departure.activities[0]
    leg.name = "Estimated overnight flight"
    leg.estimated_end_time = "09:00"
    leg.timing = ActivityTiming(
        end_day_offset=1, start_utc_offset_minutes=330, end_utc_offset_minutes=540
    )
    leg.estimated_duration_minutes = 450
    departure.overnight_location = departure.ending_location
    departure.accommodation = AccommodationPlan(
        preference="auto", area=departure.ending_location, requirements=[]
    )
    transfer = Activity(
        activity_id="transfer",
        activity_type="transportation",
        name="Airport transfer",
        description="Local taxi to city",
        location=arrival.starting_location,
        estimated_start_time="07:00",
        estimated_end_time="08:00",
        estimated_duration_minutes=60,
        mandatory=False,
        destination_id=None,
        assumptions=[],
    )
    meal = transfer.model_copy(
        update={
            "activity_type": "meal",
            "name": "Breakfast",
            "description": "Meal break",
            "estimated_start_time": "08:00",
            "estimated_end_time": "08:30",
            "estimated_duration_minutes": 30,
        }
    )
    arrival.activities = [transfer, meal, *arrival.activities]
    plan = ItineraryResult.model_validate_json(plan.model_dump_json())
    assert {"activity_overlap", "lodging_during_transit", "overnight_count"} <= _validate(
        case, plan
    )
    provider = ScriptedProvider((plan, 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    assert len(provider.calls) == 1
    repaired = response.json()["itinerary"]
    assert repaired["days"][0]["overnight_location"] is None
    assert repaired["days"][0]["accommodation"] is None
    assert repaired["trip_overview"]["overnight_stays"] == 0
    assert [
        activity["estimated_start_time"] for activity in repaired["days"][1]["activities"][:3]
    ] == ["09:30", "10:30", "11:00"]
    assert repaired["days"][1]["activities"][2]["name"] == arrival.activities[2].name

    # An explicit timing constraint must continue through semantic correction.
    requirements = normalize_requirements(case.inputs).normalized_requirements
    requirements.special_instructions = "Keep breakfast at 08:00."
    assert "activity_overlap" in {
        issue.code
        for issue in validate_itinerary(repair_draft(plan, requirements), requirements).errors
    }


async def test_tokyo_to_almaty_canonicalizes_source_and_catalog_without_correction() -> None:
    case = EvaluationCase(
        "tokyo-almaty",
        TravelRequirementsInput(
            starting_location="Tokyo, Japan",
            destinations=["Almaty, Kazakhstan"],
            traveller_count=1,
            trip_duration_days=4,
        ),
        (Place("Almaty, Kazakhstan", "Almaty", "city"),),
        "draft",
        False,
    )
    draft = fixture_itinerary(case)
    almaty = draft.destinations[0]
    almaty.original_destination = "Almaty"
    almaty.country = "Kazakhstan"
    almaty.region = None
    origin = almaty.model_copy(
        update={
            "destination_id": "origin",
            "original_destination": "Tokyo, Japan",
            "recognized_name": "Tokyo",
            "city": "Tokyo",
            "country": "Japan",
        }
    )
    draft.destinations.insert(0, origin)
    first = draft.days[0].activities[0]
    first.name = "Estimated flight to Almaty"
    first.description = "Connecting flights assumed."
    visits = [
        ("Visit Kok Tobe", "Kok Tobe, Almaty, Kazakhstan"),
        ("Visit Green Bazaar", "Almaty, Kazakhstan"),
        ("Visit Central State Museum", "Central State Museum, Almaty, Kazakhstan"),
    ]
    for day, (name, location) in zip(draft.days, visits, strict=False):
        activity = day.activities[-1]
        activity.activity_type = "sightseeing"
        activity.name, activity.location = name, location
        activity.description = "Explore the named place."
        activity.destination_id = almaty.destination_id
        activity.mandatory = True
    provider = ScriptedProvider((draft, 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    result = response.json()
    assert len(provider.calls) == 1
    assert result["itinerary"]["destinations"][0]["source"] == "discovered"
    assert result["itinerary"]["destinations"][1]["original_destination"] == "Almaty, Kazakhstan"
    attractions = [
        item
        for item in result["itinerary"]["destinations"]
        if item["destination_type"] == "attraction"
    ]
    assert len(attractions) == 3 and all(item["image_search"] for item in attractions)
    assert any(
        issue["code"] == "flight_connection_unspecified" and issue["severity"] == "warning"
        for issue in result["validation"]["issues"]
    )


def test_overlap_diagnostics_identify_both_windows_and_duration() -> None:
    case = CASE_BY_NAME["overnight"]
    plan = fixture_itinerary(case)
    leg = plan.days[0].activities[0]
    leg.timing = ActivityTiming(
        end_day_offset=1, start_utc_offset_minutes=540, end_utc_offset_minutes=300
    )
    leg.estimated_duration_minutes = 720
    visit = plan.days[1].activities[0]
    visit.estimated_start_time = "05:30"
    visit.estimated_end_time = "07:00"
    visit.estimated_duration_minutes = 90
    requirements = normalize_requirements(case.inputs).normalized_requirements
    issue = next(
        issue
        for issue in validate_itinerary(plan, requirements).errors
        if issue.code == "activity_overlap"
    )
    assert issue.schedule is not None and issue.schedule.overlap_minutes == 30
    assert issue.schedule.activity.start_time == "05:30"
    assert issue.schedule.activity.day_number == 2
    assert issue.schedule.conflicting_activity is not None
    assert issue.schedule.conflicting_activity.end_time == "06:00"
    assert issue.schedule.conflicting_activity.end_day_number == 2
    assert issue.schedule.conflicting_activity.start_utc_offset_minutes == 540


def test_normalized_location_identity_with_or_without_commas() -> None:
    from app.itinerary.provenance import identity_matches, labels_connected

    case = CASE_BY_NAME["single-city"]
    city = fixture_itinerary(case).destinations[0]
    city.recognized_name = city.city = "Almaty"
    city.region = None
    city.country = "Kazakhstan"
    assert identity_matches(city, "Almaty Kazakhstan")
    assert identity_matches(city, "Almaty, Kazakhstan")
    assert not identity_matches(city, "Almaty Japan")
    assert labels_connected("Tokyo Japan", "Tokyo, Japan")
    assert not labels_connected("Tokyo Japan", "Tokyo, Kazakhstan")


def test_schedule_reconciliation_preserves_durations_and_fixed_transport() -> None:
    case = CASE_BY_NAME["mandatory-attraction"]
    plan = fixture_itinerary(case)
    day = plan.days[0]
    travel, visit = day.activities[:2]
    visit.estimated_start_time = "09:45"
    visit.estimated_end_time = "11:15"
    meal = visit.model_copy(
        update={
            "activity_type": "meal",
            "name": "Lunch",
            "description": "Meal break",
            "destination_id": None,
            "mandatory": False,
            "estimated_start_time": "11:20",
            "estimated_end_time": "12:20",
            "estimated_duration_minutes": 60,
        }
    )
    day.activities = [travel, visit, meal]
    plan = ItineraryResult.model_validate_json(plan.model_dump_json())
    requirements = normalize_requirements(case.inputs).normalized_requirements
    repaired = repair_draft(plan, requirements)
    assert not validate_itinerary(repaired, requirements).errors
    assert repaired.days[0].activities[0] == plan.days[0].activities[0]
    assert [a.estimated_start_time for a in repaired.days[0].activities] == [
        "08:00",
        "10:00",
        "11:30",
    ]
    assert [a.estimated_duration_minutes for a in repaired.days[0].activities] == [120, 90, 60]
    plan.days[0].activities[2].name = "Reserved lunch"
    assert "activity_overlap" in _validate(case, repair_draft(plan, requirements))


def test_full_local_day_targets_evening_activities_and_dinner() -> None:
    case = CASE_BY_NAME["mandatory-attraction"]
    plan = fixture_itinerary(case)
    day = plan.days[0]
    day.day_type = "sightseeing"
    day.starting_location = day.ending_location
    day.activities = [
        activity for activity in day.activities if activity.activity_type == "sightseeing"
    ]
    visit = day.activities[0]
    visit.estimated_start_time = "15:00"
    visit.estimated_end_time = "17:00"
    visit.estimated_duration_minutes = 120
    requirements = normalize_requirements(case.inputs).normalized_requirements
    requirements.special_instructions = "Prefer vegetarian food."
    day.warnings = ["Check attraction opening hours."]
    warnings = review_quality(plan, requirements, 0).warnings
    assert any(w.code == "short_sightseeing_day" for w in warnings)
    dinner = visit.model_copy(
        update={
            "activity_type": "meal",
            "name": "Dinner",
            "estimated_start_time": "20:00",
            "estimated_end_time": "21:00",
            "estimated_duration_minutes": 60,
        }
    )
    day.activities.append(dinner)
    assert any(
        w.code == "evening_activity_missing" for w in review_quality(plan, requirements, 0).warnings
    )
    evening = visit.model_copy(
        update={
            "activity_type": "leisure",
            "name": "Evening garden promenade",
            "estimated_start_time": "18:00",
            "estimated_end_time": "19:30",
            "estimated_duration_minutes": 90,
        }
    )
    day.activities.insert(1, evening)
    assert not any(
        w.code in {"short_sightseeing_day", "evening_activity_missing"}
        for w in review_quality(plan, requirements, 0).warnings
    )
    evening.name = "Evening Leisure"
    evening.location = day.ending_location
    assert any(
        w.code == "evening_activity_missing" for w in review_quality(plan, requirements, 0).warnings
    )
    evening.name = "Free time"
    assert any(
        w.code == "evening_activity_missing" for w in review_quality(plan, requirements, 0).warnings
    )
    day.activities = [visit]
    requirements.special_instructions = "Avoid evening activities."
    assert not any(
        w.code == "short_sightseeing_day" for w in review_quality(plan, requirements, 0).warnings
    )
    requirements.special_instructions = None
    day.day_type = "travel"
    assert not any(
        w.code == "short_sightseeing_day" for w in review_quality(plan, requirements, 0).warnings
    )
