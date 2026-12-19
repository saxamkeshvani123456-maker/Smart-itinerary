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
from app.itinerary.provenance import identity_matches, reconcile_provenance
from app.itinerary.quality import review_quality
from app.itinerary.repairs import repair_draft, repair_draft_with_telemetry
from app.itinerary.schemas import (
    AccommodationPlan,
    Activity,
    ActivityTiming,
    Destination,
    ImageSearchHint,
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


@pytest.mark.parametrize(
    (
        "origin",
        "city",
        "country",
        "departure",
        "duration",
        "origin_offset",
        "arrival_offset",
        "reported",
        "expected",
    ),
    [
        ("Mumbai", "Queenstown", "New Zealand", "01:00", 1300, 330, 780, "23:58", "06:10"),
        ("Queenstown", "Mumbai", "India", "14:00", 1200, 780, 330, "16:00", "02:30"),
        ("Boston", "London", "United Kingdom", "21:30", 450, -240, 60, "15:00", "10:00"),
    ],
)
async def test_conflicting_estimated_arrival_uses_elapsed_time_before_moving_visits(
    origin: str,
    city: str,
    country: str,
    departure: str,
    duration: int,
    origin_offset: int,
    arrival_offset: int,
    reported: str,
    expected: str,
) -> None:
    place = Place(f"{city}, {country}", city, "city")
    case = replace(
        CASE_BY_NAME["overnight"],
        inputs=TravelRequirementsInput(
            starting_location=origin,
            destinations=[place.name],
            traveller_count=1,
            trip_type="one_way",
            trip_duration_days=2,
        ),
        places=(place,),
    )
    plan = fixture_itinerary(case)
    plan.destinations[0].country = country
    plan.destinations[0].region = None
    leg = plan.days[0].activities[0]
    leg.name = "Estimated connecting flights via hub"
    leg.estimated_start_time = departure
    leg.estimated_end_time = reported
    leg.estimated_duration_minutes = duration
    leg.timing = ActivityTiming(
        end_day_offset=1,
        start_utc_offset_minutes=origin_offset,
        end_utc_offset_minutes=arrival_offset,
    )
    arrival = plan.days[1].activities[0]
    arrival.assumptions = ["Reserved visit."]
    provider = ScriptedProvider((plan, 1), (plan, 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    result = response.json()
    actual = result["itinerary"]["days"][0]["activities"][0]
    assert (actual["estimated_end_time"], actual["estimated_duration_minutes"]) == (
        expected,
        duration,
    )
    assert result["itinerary"]["days"][1]["activities"][0] == arrival.model_dump(mode="json")
    assert result["validation"]["metrics"]["schedule_conflicts"] == 0
    assert len(provider.calls) == 1


@pytest.mark.parametrize("constraint", ["booked", "request", "different_day", "consistent_leg"])
def test_arrival_repair_preserves_fixed_and_uncorroborated_clocks(constraint: str) -> None:
    case = CASE_BY_NAME["overnight"]
    plan = fixture_itinerary(case)
    requirements = normalize_requirements(case.inputs).normalized_requirements
    leg = plan.days[0].activities[0]
    leg.estimated_end_time = "15:00"
    assert leg.timing is not None
    # The fixture departs at 22:00 and the first destination visit starts at 10:30.
    plan.days[1].activities[0].assumptions = ["Reserved visit."]
    if constraint == "booked":
        leg.assumptions = ["Booked train."]
    elif constraint == "request":
        requirements.special_instructions = "Arrive at 15:00."
    elif constraint == "different_day":
        leg.estimated_duration_minutes = 60
    else:
        leg.estimated_duration_minutes = 1020
    result = repair_draft_with_telemetry(plan, requirements)
    assert result.plan.days[0].activities[0].estimated_end_time == "15:00"
    assert "activity_overlap" in {
        issue.code for issue in validate_itinerary(result.plan, requirements).errors
    }


def test_same_day_connection_uses_the_next_departure_as_evidence() -> None:
    case = CASE_BY_NAME["mandatory-attraction"]
    plan = fixture_itinerary(case)
    requirements = normalize_requirements(case.inputs).normalized_requirements
    leg, visit = plan.days[0].activities[:2]
    leg.estimated_start_time = "05:30"
    leg.estimated_end_time = "12:15"
    leg.estimated_duration_minutes = 90
    leg.timing = ActivityTiming(
        end_day_offset=0, start_utc_offset_minutes=300, end_utc_offset_minutes=360
    )
    result = repair_draft_with_telemetry(plan, requirements)
    repaired_leg = result.plan.days[0].activities[0]
    assert (repaired_leg.estimated_end_time, repaired_leg.estimated_duration_minutes) == (
        "08:00",
        90,
    )
    assert result.plan.days[0].activities[1] == visit
    assert not validate_itinerary(result.plan, requirements).errors
    assert not repair_draft_with_telemetry(result.plan, requirements).records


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


def test_global_location_identity_handles_diacritics_parentheticals_wrappers_and_subregions() -> (
    None
):
    from app.itinerary.provenance import identity_matches, labels_connected

    zurich = Destination(
        destination_id="zrh",
        original_destination="Zürich, Switzerland",
        recognized_name="Zurich",
        destination_type="city",
        city="Zurich",
        region=None,
        country="Switzerland",
        source="requested",
        mandatory=True,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    assert identity_matches(zurich, "Zürich, Switzerland")
    assert identity_matches(zurich, "Zurich (Switzerland)")
    assert not identity_matches(zurich, "Zurich, Germany")

    fiji = zurich.model_copy(
        update={
            "destination_id": "fj",
            "original_destination": "Fiji",
            "recognized_name": "Fiji Islands",
            "destination_type": "region",
            "city": None,
            "region": "Fiji",
            "country": "Fiji",
        }
    )
    assert identity_matches(fiji, "Fiji")
    assert identity_matches(fiji, "Republic of Fiji")

    nadi = zurich.model_copy(
        update={
            "destination_id": "nan",
            "original_destination": "Nadi, Viti Levu, Fiji",
            "recognized_name": "Nadi",
            "destination_type": "city",
            "city": "Nadi",
            "region": None,
            "country": "Fiji",
        }
    )
    assert identity_matches(nadi, "Nadi, Viti Levu, Fiji")
    assert identity_matches(nadi, "Fiji, Nadi")
    assert identity_matches(nadi, "Nadi (Fiji)")

    queenstown = zurich.model_copy(
        update={
            "destination_id": "zqn",
            "recognized_name": "Queenstown",
            "city": "Queenstown",
            "region": "Otago, South Island",
            "country": "New Zealand",
        }
    )
    assert identity_matches(queenstown, "Queenstown, Otago, New Zealand")

    st_lucia = zurich.model_copy(
        update={
            "destination_id": "slu",
            "recognized_name": "Saint Lucia",
            "destination_type": "region",
            "city": None,
            "region": None,
            "country": "Saint Lucia",
        }
    )
    assert identity_matches(st_lucia, "St. Lucia")
    assert labels_connected("Jaipur, Rajasthan, India", "Jaipur, India")
    assert labels_connected("Nadi International Airport, Nadi, Fiji", "Nadi, Fiji")
    assert labels_connected("Cox’s Bazar, Bangladesh", "Cox's Bazar, Bangladesh")
    assert not labels_connected("Tokyo, Japan", "Tokyo, Kazakhstan")

    jaipur = zurich.model_copy(
        update={
            "recognized_name": "Jaipur",
            "city": "Jaipur",
            "region": "Rajasthan",
            "country": "India",
        }
    )
    assert not identity_matches(jaipur, "Jaipur, Gujarat, India")


async def test_reconcile_schedule_repairs_arrival_day_with_preferences_and_opening_hours() -> None:
    case = CASE_BY_NAME["overnight"]
    plan = fixture_itinerary(case)
    departure, arrival = plan.days
    leg = departure.activities[0]
    leg.estimated_end_time = "09:00"
    leg.timing = ActivityTiming(
        end_day_offset=1, start_utc_offset_minutes=360, end_utc_offset_minutes=720
    )
    leg.estimated_duration_minutes = 450
    departure.overnight_location = departure.ending_location
    departure.accommodation = AccommodationPlan(
        preference="auto", area=departure.ending_location, requirements=[]
    )
    bus = Activity(
        activity_id="bus",
        activity_type="transportation",
        name="Airport bus to resort",
        description="Local shuttle runs every 30 minutes from 07:00-22:00.",
        location=arrival.starting_location,
        estimated_start_time="08:00",
        estimated_end_time="08:45",
        estimated_duration_minutes=45,
        mandatory=False,
        destination_id=None,
        assumptions=[],
    )
    museum = arrival.activities[0].model_copy(
        update={
            "description": "Explore gallery; typical opening hours 09:00-17:00.",
            "estimated_start_time": "08:50",
            "estimated_end_time": "10:20",
            "estimated_duration_minutes": 90,
        }
    )
    arrival.activities = [bus, museum, *arrival.activities[1:]]
    plan = ItineraryResult.model_validate_json(plan.model_dump_json())
    requirements = normalize_requirements(
        case.inputs.model_copy(
            update={
                "avoid_preferences": ["Crowded places"],
                "special_instructions": "Prefer vegetarian food.",
            }
        )
    ).normalized_requirements
    repaired = repair_draft(plan, requirements)
    assert not validate_itinerary(repaired, requirements).errors
    assert repaired.days[0].overnight_location is None
    assert repaired.trip_overview is not None and repaired.trip_overview.overnight_stays == 0
    assert [a.estimated_start_time for a in repaired.days[1].activities[:2]] == ["09:30", "10:15"]

    # Explicit night driving limit prevents shifting local driving into >= 22:00.
    late_leg = leg.model_copy(
        update={"estimated_end_time": "21:30", "estimated_duration_minutes": 1200}
    )
    plan.days[0].activities[0] = late_leg
    plan.days[1].activities[0] = bus.model_copy(
        update={
            "name": "Private car transfer",
            "estimated_start_time": "21:15",
            "estimated_end_time": "22:00",
            "estimated_duration_minutes": 45,
        }
    )
    night_req = requirements.model_copy(update={"avoid_preferences": ["Night driving"]})
    assert "activity_overlap" in {
        issue.code for issue in validate_itinerary(repair_draft(plan, night_req), night_req).errors
    }


def test_unrequested_origin_gateway_and_sublocality_attractions_repair_globally() -> None:
    case = CASE_BY_NAME["single-city"]
    plan = fixture_itinerary(case)
    japan = plan.destinations[0].model_copy(
        update={
            "destination_id": "dest-jp",
            "request_ref": "req-1",
            "original_destination": "Japan",
            "recognized_name": "Japan",
            "destination_type": "region",
            "city": None,
            "region": None,
            "country": "Japan",
            "source": "requested",
            "mandatory": True,
        }
    )
    origin_gateway = Destination(
        destination_id="origin-gw",
        original_destination="Dhaka, Bangladesh",
        recognized_name="Dhaka International Airport",
        destination_type="city",
        city="Dhaka",
        region=None,
        country="Bangladesh",
        source="requested",
        mandatory=True,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    tokyo = Destination(
        destination_id="city-tokyo",
        original_destination=None,
        recognized_name="Tokyo",
        destination_type="city",
        city="Tokyo",
        region=None,
        country="Japan",
        source="discovered",
        mandatory=False,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    plan.destinations = [origin_gateway, japan, tokyo]
    visit_tokyo = (
        plan.days[0]
        .activities[1]
        .model_copy(
            update={
                "activity_type": "sightseeing",
                "name": "Senso-ji Temple",
                "location": "Asakusa, Tokyo, Japan",
                "destination_id": "city-tokyo",
                "mandatory": False,
            }
        )
    )
    visit_kyoto = (
        plan.days[0]
        .activities[1]
        .model_copy(
            update={
                "activity_type": "sightseeing",
                "name": "Kiyomizu-dera",
                "location": "Kiyomizu-dera, Kyoto, Japan",
                "destination_id": "dest-jp",
                "mandatory": False,
                "estimated_start_time": "14:00",
                "estimated_end_time": "15:30",
                "estimated_duration_minutes": 90,
            }
        )
    )
    plan.days[0].activities = [plan.days[0].activities[0], visit_tokyo, visit_kyoto]
    requirements = normalize_requirements(
        case.inputs.model_copy(
            update={"starting_location": "Dhaka, Bangladesh", "destinations": ["Japan"]}
        )
    ).normalized_requirements
    plan, _ = reconcile_provenance(plan, requirements.destinations)
    repaired = repair_draft(plan, requirements)
    assert repaired.destinations[0].source == "discovered"
    assert repaired.destinations[0].original_destination is None
    assert repaired.days[0].activities[1].destination_id == "visit-d1-a2"
    assert repaired.days[0].activities[2].destination_id == "visit-d1-a3"
    attractions = [d for d in repaired.destinations if d.destination_type == "attraction"]
    assert len(attractions) == 2 and all(a.image_search is not None for a in attractions)


async def test_utc6_to_utc12_cross_timezone_overnight_correction_succeeds() -> None:
    case = EvaluationCase(
        "dhaka-fiji",
        TravelRequirementsInput(
            starting_location="Dhaka, Bangladesh",
            destinations=["Fiji"],
            traveller_count=1,
            trip_duration_days=3,
        ),
        (Place("Nadi, Fiji", "Nadi", "city"),),
        "draft",
        False,
    )
    initial = fixture_itinerary(case)
    initial.destinations[0].request_ref = "req-1"
    initial.destinations[0].original_destination = "Fiji"
    initial.destinations[0].recognized_name = "Fiji Islands"
    initial.destinations[0].destination_type = "region"
    initial.destinations[0].city = None
    initial.destinations[0].region = "Fiji"
    initial.destinations[0].country = "Fiji"
    attraction = Destination(
        destination_id="attr-sri",
        original_destination=None,
        recognized_name="Sri Siva Subramaniya Temple",
        destination_type="attraction",
        city="Nadi",
        region="Viti Levu",
        country="Fiji",
        source="discovered",
        mandatory=False,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    initial.destinations.append(attraction)
    assert initial.trip_overview is not None
    initial.trip_overview.ordered_regions = ["Nadi, Fiji"]
    initial.days[0].activities = [
        Activity(
            activity_id="d1-a1",
            activity_type="transportation",
            name="Flight from Dhaka to Nadi via Singapore",
            description="Long-haul international flights.",
            location="Dhaka, Bangladesh to Nadi, Fiji",
            estimated_start_time="10:00",
            estimated_end_time="23:59",
            estimated_duration_minutes=1919,
            mandatory=False,
            destination_id=None,
            assumptions=["Unverified schedule."],
            timing=ActivityTiming(
                end_day_offset=1, start_utc_offset_minutes=360, end_utc_offset_minutes=720
            ),
        )
    ]
    initial.days[0].ending_location = "Nadi, Fiji"
    initial.days[1].starting_location = "Nadi, Fiji"
    initial.days[1].ending_location = "Nadi, Fiji"
    initial.days[1].overnight_location = "Nadi, Fiji"
    initial.days[1].activities = [
        Activity(
            activity_id="d2-a1",
            activity_type="meal",
            name="Arrival lunch",
            description="Lunch break.",
            location="Nadi, Fiji",
            estimated_start_time="12:00",
            estimated_end_time="13:30",
            estimated_duration_minutes=90,
            mandatory=False,
            destination_id=None,
            assumptions=[],
        ),
        Activity(
            activity_id="d2-a2",
            activity_type="sightseeing",
            name="Visit Sri Siva Subramaniya Temple",
            description="Temple visit.",
            location="Sri Siva Subramaniya Temple, Nadi, Fiji",
            estimated_start_time="14:00",
            estimated_end_time="15:00",
            estimated_duration_minutes=60,
            mandatory=False,
            destination_id="attr-sri",
            assumptions=[],
        ),
    ]
    initial.days[2].starting_location = "Nadi, Fiji"
    initial.days[2].ending_location = "Dhaka, Bangladesh"
    initial.days[2].activities = [
        Activity(
            activity_id="d3-a1",
            activity_type="transportation",
            name="Return flight to Dhaka",
            description="Return flight.",
            location="Nadi, Fiji to Dhaka, Bangladesh",
            estimated_start_time="08:00",
            estimated_end_time="16:00",
            estimated_duration_minutes=840,
            mandatory=False,
            destination_id=None,
            assumptions=[],
            timing=ActivityTiming(
                end_day_offset=0, start_utc_offset_minutes=720, end_utc_offset_minutes=360
            ),
        )
    ]

    # After semantic correction sets a realistic 10:30 arrival instead of the 23:59 placeholder,
    # both Fiji identity and schedule pass cleanly.
    corrected = initial.model_copy(deep=True)
    corrected.days[0].activities[0] = (
        initial.days[0]
        .activities[0]
        .model_copy(update={"estimated_end_time": "10:30", "estimated_duration_minutes": 1110})
    )
    provider = ScriptedProvider((initial, 1), (corrected, 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    assert len(provider.calls) == 2
    assert "Use the computed local arrival for every leg" in provider.instructions[1]


async def test_jamnagar_to_japan_rejects_direct_flight_and_deduplicates_ordered_regions() -> None:
    case = EvaluationCase(
        "jamnagar-japan",
        TravelRequirementsInput(
            starting_location="Jamnagar, Gujarat, India",
            destinations=["Japan"],
            traveller_count=2,
            trip_duration_days=4,
        ),
        (Place("Kyoto, Japan", "Kyoto", "city"),),
        "draft",
        False,
    )
    bad_draft = fixture_itinerary(case)
    bad_draft.destinations[0].request_ref = "req-1"
    bad_draft.destinations[0].original_destination = "Japan"
    bad_draft.destinations[0].recognized_name = "Japan"
    bad_draft.destinations[0].destination_type = "region"
    bad_draft.destinations[0].city = None
    bad_draft.destinations[0].region = None
    bad_draft.destinations[0].country = "Japan"
    fushimi = Destination(
        destination_id="attr-fushimi",
        original_destination=None,
        recognized_name="Fushimi Inari Taisha",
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
    bad_draft.destinations.append(fushimi)
    assert bad_draft.trip_overview is not None
    bad_draft.trip_overview.ordered_regions = [
        "Jamnagar",
        "Jamnagar, Gujarat",
        "Kyoto, Japan",
        "Kyoto",
        "Tokyo, Japan",
        "Jamnagar, Gujarat",
        "Jamnagar",
    ]
    bad_draft.days[0].activities = [
        Activity(
            activity_id="d1-a1",
            activity_type="transportation",
            name="Direct flight from Jamnagar to Tokyo",
            description="Nonstop international flight from Jamnagar Airport to Tokyo.",
            location="Jamnagar, Gujarat, India to Tokyo, Japan",
            estimated_start_time="10:00",
            estimated_end_time="20:00",
            estimated_duration_minutes=600,
            mandatory=False,
            destination_id=None,
            assumptions=[],
            timing=ActivityTiming(
                end_day_offset=0, start_utc_offset_minutes=330, end_utc_offset_minutes=540
            ),
        )
    ]
    bad_draft.days[0].ending_location = "Tokyo, Japan"
    bad_draft.days[0].overnight_location = "Tokyo, Japan"
    bad_draft.days[1].starting_location = "Tokyo, Japan"
    bad_draft.days[1].ending_location = "Kyoto, Japan"
    bad_draft.days[1].overnight_location = "Kyoto, Japan"
    bad_draft.days[1].activities = [
        Activity(
            activity_id="d2-a1",
            activity_type="sightseeing",
            name="Visit Fushimi Inari Taisha",
            description="Morning shrine walk.",
            location="Fushimi Inari Taisha, Kyoto, Japan",
            estimated_start_time="09:00",
            estimated_end_time="11:30",
            estimated_duration_minutes=150,
            mandatory=False,
            destination_id="attr-fushimi",
            assumptions=[],
        )
    ]
    bad_draft.days[2].starting_location = "Kyoto, Japan"
    bad_draft.days[2].ending_location = "Kyoto, Japan"
    bad_draft.days[2].overnight_location = "Kyoto, Japan"
    bad_draft.days[2].activities = [
        Activity(
            activity_id="d3-a1",
            activity_type="sightseeing",
            name="Explore Fushimi Inari Taisha lower path",
            description="Return walk.",
            location="Fushimi Inari Taisha, Kyoto, Japan",
            estimated_start_time="09:00",
            estimated_end_time="11:00",
            estimated_duration_minutes=120,
            mandatory=False,
            destination_id="attr-fushimi",
            assumptions=[],
        )
    ]
    bad_draft.days[3].starting_location = "Kyoto, Japan"
    bad_draft.days[3].ending_location = "Jamnagar, Gujarat, India"
    bad_draft.days[3].activities = [
        Activity(
            activity_id="d4-a1",
            activity_type="transportation",
            name="Return flight and rail transfer to Jamnagar",
            description="Indicative return via Mumbai hub; verify timetables.",
            location="Kyoto, Japan → Jamnagar, Gujarat, India",
            estimated_start_time="09:00",
            estimated_end_time="21:00",
            estimated_duration_minutes=930,
            mandatory=False,
            destination_id=None,
            assumptions=["Timetables unverified."],
            timing=ActivityTiming(
                end_day_offset=0, start_utc_offset_minutes=540, end_utc_offset_minutes=330
            ),
        )
    ]

    corrected = bad_draft.model_copy(deep=True)
    corrected.days[0].activities = [
        Activity(
            activity_id="d1-a1",
            activity_type="transportation",
            name="Road or domestic feeder from Jamnagar to Mumbai hub",
            description="Indicative feeder leg; verify schedule separately.",
            location="Jamnagar, Gujarat, India to Mumbai, India",
            estimated_start_time="07:00",
            estimated_end_time="08:30",
            estimated_duration_minutes=90,
            mandatory=False,
            destination_id=None,
            assumptions=["Unverified schedule."],
        ),
        Activity(
            activity_id="d1-a2",
            activity_type="transportation",
            name="Indicative connecting flight from Mumbai to Tokyo",
            description="Suggested gateway connection via Singapore or hub; unverified schedule.",
            location="Mumbai, India to Tokyo, Japan",
            estimated_start_time="11:00",
            estimated_end_time="23:30",
            estimated_duration_minutes=540,
            mandatory=False,
            destination_id=None,
            assumptions=["Verify airline schedules."],
            timing=ActivityTiming(
                end_day_offset=0, start_utc_offset_minutes=330, end_utc_offset_minutes=540
            ),
        ),
    ]
    provider = ScriptedProvider((bad_draft, 1), (corrected, 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    assert len(provider.calls) == 2
    assert "Remove direct or nonstop flight claims" in provider.instructions[1]
    overview = response.json()["itinerary"]["trip_overview"]
    assert overview["ordered_regions"] == ["Kyoto, Japan", "Tokyo, Japan"]


async def test_multi_day_transit_filler_order_and_image_hint_mismatch_recover() -> None:
    case = EvaluationCase(
        "d5ced10e-repro",
        TravelRequirementsInput(
            starting_location="Jamnagar, Gujarat, India",
            destinations=["Auckland, New Zealand", "Rotorua, New Zealand"],
            traveller_count=2,
            trip_duration_days=4,
        ),
        (
            Place("Auckland, New Zealand", "Auckland", "city"),
            Place("Rotorua, New Zealand", "Rotorua", "city"),
        ),
        "draft",
        False,
    )
    broken = fixture_itinerary(case)
    assert broken.trip_overview is not None
    broken.destinations = [
        Destination(
            destination_id="dest-akl",
            request_ref="req-1",
            original_destination="Auckland, New Zealand",
            recognized_name="Auckland",
            destination_type="city",
            city="Auckland",
            region=None,
            country="New Zealand",
            source="requested",
            mandatory=True,
            associated_attraction_ids=[],
            uncertainty=None,
            image_search=None,
        ),
        Destination(
            destination_id="dest-rot",
            request_ref="req-2",
            original_destination="Rotorua, New Zealand",
            recognized_name="Rotorua",
            destination_type="city",
            city="Rotorua",
            region="Bay of Plenty",
            country="New Zealand",
            source="requested",
            mandatory=True,
            associated_attraction_ids=[],
            uncertainty=None,
            image_search=None,
        ),
        Destination(
            destination_id="attr-sky",
            original_destination=None,
            recognized_name="Sky Tower",
            destination_type="attraction",
            city="Auckland",
            region=None,
            country="New Zealand",
            source="discovered",
            mandatory=False,
            associated_attraction_ids=[],
            uncertainty=None,
            image_search=ImageSearchHint(
                attraction_name="Old Wrong Name",
                city="Auckland",
                region=None,
                country="New Zealand",
                query="Old Wrong Name",
            ),
        ),
    ]
    broken.days[0].activities = [
        Activity(
            activity_id="d1-a1",
            activity_type="transportation",
            name="Indicative multi-leg travel from Jamnagar to Auckland",
            description="Long-haul flights; schedules unverified.",
            location="Jamnagar, Gujarat, India to Auckland, New Zealand",
            estimated_start_time="18:00",
            estimated_end_time="23:59",
            estimated_duration_minutes=2759,
            mandatory=False,
            destination_id=None,
            assumptions=[],
            timing=ActivityTiming(
                end_day_offset=2, start_utc_offset_minutes=300, end_utc_offset_minutes=780
            ),
        )
    ]
    broken.days[0].ending_location = "Auckland, New Zealand"
    broken.days[1].starting_location = "Auckland, New Zealand"
    broken.days[1].ending_location = "Auckland, New Zealand"
    broken.days[1].activities = [
        Activity(
            activity_id="d2-a1",
            activity_type="transportation",
            name="In transit continuation",
            description="Continuing overnight transit.",
            location="En route to Auckland",
            estimated_start_time="00:00",
            estimated_end_time="23:59",
            estimated_duration_minutes=1439,
            mandatory=False,
            destination_id=None,
            assumptions=[],
        )
    ]
    broken.days[2].starting_location = "Auckland, New Zealand"
    broken.days[2].ending_location = "Rotorua, New Zealand"
    broken.days[2].overnight_location = "Rotorua, New Zealand"
    broken.days[2].activities = [
        Activity(
            activity_id="d3-a1",
            activity_type="sightseeing",
            name="Visit Sky Tower",
            description="City panorama.",
            location="Sky Tower, Auckland, New Zealand",
            estimated_start_time="09:00",
            estimated_end_time="11:00",
            estimated_duration_minutes=120,
            mandatory=False,
            destination_id="attr-sky",
            assumptions=[],
        ),
        Activity(
            activity_id="d3-a2",
            activity_type="transportation",
            name="Drive to Rotorua",
            description="Intercity transfer.",
            location="Auckland, New Zealand to Rotorua, New Zealand",
            estimated_start_time="14:00",
            estimated_end_time="17:00",
            estimated_duration_minutes=180,
            mandatory=False,
            destination_id=None,
            assumptions=[],
        ),
    ]
    broken.days[3].starting_location = "Rotorua, New Zealand"
    broken.days[3].ending_location = "Jamnagar, Gujarat, India"
    broken.days[3].activities = [
        Activity(
            activity_id="d4-a1",
            activity_type="transportation",
            name="Depart Rotorua",
            description="Indicative return flight back to Jamnagar via gateway hub.",
            location="Rotorua, New Zealand → Jamnagar, Gujarat, India",
            estimated_start_time="09:00",
            estimated_end_time="22:00",
            estimated_duration_minutes=1260,
            mandatory=False,
            destination_id=None,
            assumptions=[],
            timing=ActivityTiming(
                end_day_offset=0, start_utc_offset_minutes=780, end_utc_offset_minutes=300
            ),
        )
    ]

    corrected = broken.model_copy(deep=True)
    corrected.days[0].activities[0] = (
        broken.days[0]
        .activities[0]
        .model_copy(
            update={
                "estimated_end_time": "22:00",
                "estimated_duration_minutes": 1200,
                "timing": ActivityTiming(
                    end_day_offset=1, start_utc_offset_minutes=300, end_utc_offset_minutes=780
                ),
            }
        )
    )
    corrected.days[1].activities = [
        Activity(
            activity_id="d2-a1",
            activity_type="rest",
            name="Rest and settle on late arrival",
            description="Light arrival evening after long flight.",
            location="Auckland, New Zealand",
            estimated_start_time="22:30",
            estimated_end_time="23:30",
            estimated_duration_minutes=60,
            mandatory=False,
            destination_id=None,
            assumptions=[],
        )
    ]
    corrected.days[1].overnight_location = "Auckland, New Zealand"
    provider = ScriptedProvider((broken, 1), (corrected, 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    assert len(provider.calls) == 2
    assert (
        "leave intermediate transit days free of duplicate activities" in provider.instructions[1]
    )
    dest_sky = next(
        d for d in response.json()["itinerary"]["destinations"] if d["destination_id"] == "attr-sky"
    )
    assert dest_sky["image_search"]["attraction_name"] == "Sky Tower"


def test_multiple_requested_attractions_and_genuine_travel_day_are_preserved() -> None:
    case = CASE_BY_NAME["same-city-attractions"]
    plan = fixture_itinerary(case)
    requirements = normalize_requirements(case.inputs).normalized_requirements
    repaired = repair_draft(plan, requirements)
    report = validate_itinerary(repaired, requirements)
    assert report.errors == []
    assert report.metrics.recognized_mandatory_attractions == 2
    assert report.metrics.scheduled_mandatory_attractions == 2

    # A genuine long travel day (>180 min transit) or documented quiet evening must not warn.
    travel_case = CASE_BY_NAME["mixed-quality-baseline"]
    travel_plan = fixture_itinerary(travel_case)
    quality = review_quality(
        travel_plan, normalize_requirements(travel_case.inputs).normalized_requirements, 0
    )
    assert not any(
        w.code == "short_sightseeing_day" and w.day_number == 1 for w in quality.warnings
    )


@pytest.mark.parametrize(
    ("reported_end", "raw_duration", "can_reconcile"),
    [("23:59", 1320, True), ("23:59", 1950, False), ("18:45", 1950, False)],
)
async def test_long_haul_correction_preserves_original_duration_and_global_labels(
    reported_end: str,
    raw_duration: int,
    can_reconcile: bool,
) -> None:
    from app.itinerary.provenance import identity_matches

    nz = Destination(
        destination_id="nz",
        original_destination="New Zealand",
        recognized_name="New Zealand (North & South Islands)",
        destination_type="region",
        city=None,
        region=None,
        country="New Zealand",
        source="requested",
        mandatory=True,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    assert identity_matches(nz, "New Zealand")
    assert identity_matches(nz, "New Zealand — North Island")
    nz_only_okina = nz.model_copy(
        update={
            "recognized_name": "Nukuʻalofa",
            "destination_type": "city",
            "city": "Nuku'alofa",
            "country": "Tonga",
        }
    )
    assert identity_matches(nz_only_okina, "Nuku'alofa, Tonga")
    auckland_city = nz.model_copy(
        update={
            "recognized_name": "Auckland City",
            "destination_type": "city",
            "city": "Auckland",
            "country": "New Zealand",
        }
    )
    assert identity_matches(auckland_city, "Auckland, New Zealand")
    queenstown_island = nz.model_copy(
        update={
            "recognized_name": "Queenstown",
            "destination_type": "city",
            "city": "Queenstown",
            "region": "Otago",
            "country": "New Zealand",
        }
    )
    assert identity_matches(queenstown_island, "Queenstown, South Island, New Zealand")

    case = EvaluationCase(
        "india-nz-7df97c09",
        TravelRequirementsInput(
            starting_location="Jamnagar, Gujarat, India",
            destinations=["New Zealand"],
            traveller_count=2,
            trip_duration_days=4,
        ),
        (Place("Auckland, New Zealand", "Auckland", "city"),),
        "draft",
        False,
    )
    initial = fixture_itinerary(case)
    initial.destinations[0] = nz.model_copy(
        update={
            "destination_id": "dest-nz",
            "request_ref": "req-1",
            "recognized_name": "North Island",
            "region": "North Island",
            "country": "New Zealand",
        }
    )
    initial.days[0].activities = [
        Activity(
            activity_id="d1-a1",
            activity_type="transportation",
            name="Indicative feeder and international flight toward Auckland",
            description="Long-haul multi-leg route; schedules unverified.",
            location="Jamnagar, Gujarat, India to Auckland, New Zealand",
            estimated_start_time="22:00",
            estimated_end_time=reported_end,
            estimated_duration_minutes=raw_duration,
            mandatory=False,
            destination_id=None,
            assumptions=[],
            timing=ActivityTiming(
                end_day_offset=2, start_utc_offset_minutes=330, end_utc_offset_minutes=780
            ),
        )
    ]
    initial.days[0].ending_location = "Auckland, New Zealand"
    initial.days[1].starting_location = "Auckland, New Zealand"
    initial.days[1].ending_location = "Auckland, New Zealand"
    initial.days[1].activities = []
    initial.days[2].starting_location = "Auckland, New Zealand"
    initial.days[2].ending_location = "Auckland, New Zealand"
    initial.days[2].overnight_location = "Auckland, New Zealand"
    initial.days[2].activities = [
        Activity(
            activity_id="d3-a1",
            activity_type="leisure",
            name="Explore Auckland waterfront",
            description="Reserved waterfront walk.",
            location="Auckland, New Zealand",
            estimated_start_time="10:00",
            estimated_end_time="11:30",
            estimated_duration_minutes=90,
            mandatory=False,
            destination_id=None,
            assumptions=[],
        )
    ]
    initial.days[3].starting_location = "Auckland, New Zealand"
    initial.days[3].ending_location = "Jamnagar, Gujarat, India"
    initial.days[3].activities = [
        Activity(
            activity_id="d4-a1",
            activity_type="transportation",
            name="Return flights to Jamnagar via hub",
            description="Unverified return connections.",
            location="Auckland, New Zealand → Jamnagar, Gujarat, India",
            estimated_start_time="08:00",
            estimated_end_time="18:00",
            estimated_duration_minutes=1050,
            mandatory=False,
            destination_id=None,
            assumptions=[],
            timing=ActivityTiming(
                end_day_offset=0, start_utc_offset_minutes=780, end_utc_offset_minutes=330
            ),
        )
    ]

    corrected = initial.model_copy(deep=True)
    corrected.destinations[0] = nz.model_copy(
        update={"destination_id": "dest-nz", "request_ref": "req-1"}
    )
    corrected.days[0].activities[0] = (
        initial.days[0]
        .activities[0]
        .model_copy(
            update={
                "estimated_end_time": "08:30",
                "estimated_duration_minutes": 1620,
            }
        )
    )
    provider = ScriptedProvider((initial, 1), (corrected, 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    assert len(provider.calls) == 2
    correction_payload = json.loads(str(provider.calls[1][0]))
    assert (
        correction_payload["previous_draft"]["days"][0]["activities"][0][
            "estimated_duration_minutes"
        ]
        == raw_duration
    )
    guidance_types = {item["issue_type"] for item in correction_payload["correction_guidance"]}
    if can_reconcile:
        assert guidance_types == {"destination_label_unresolved"}
        assert (
            correction_payload["previous_draft"]["days"][0]["activities"][0]["estimated_end_time"]
            == "03:30"
        )
    else:
        assert guidance_types == {"overnight_arrival_conflict", "destination_label_unresolved"}


@pytest.mark.parametrize(
    ("city", "country"),
    [("Almaty", "Kazakhstan"), ("Kyoto", "Japan"), ("Wellington", "New Zealand")],
)
async def test_qualified_recognized_city_is_normalized_with_independent_geography(
    city: str, country: str
) -> None:
    case = EvaluationCase(
        "qualified-city",
        TravelRequirementsInput(
            starting_location="Origin", destinations=[f"{city}, {country}"], traveller_count=1
        ),
        (Place(f"{city}, {country}", city, "city"),),
        "draft",
        False,
    )
    plan = fixture_itinerary(case)
    destination = plan.destinations[0]
    destination.recognized_name = f"{city} {country}"
    destination.city, destination.region, destination.country = city, None, country
    provider = ScriptedProvider((plan, 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    assert len(provider.calls) == 1
    assert response.json()["validation"]["metrics"]["covered_destinations"] == 1


def test_lodging_metadata_recovers_only_explicit_evidence() -> None:
    case = replace(
        CASE_BY_NAME["single-city"],
        inputs=CASE_BY_NAME["single-city"].inputs.model_copy(update={"trip_duration_days": 4}),
    )
    plan = fixture_itinerary(case)
    assert plan.trip_overview is not None
    day = plan.days[1]
    original_stay = day.overnight_location
    assert original_stay and day.accommodation and day.accommodation.area == original_stay
    day.overnight_location = None
    plan.trip_overview.overnight_stays = 1
    requirements = normalize_requirements(case.inputs).normalized_requirements
    assert {"overnight_missing", "overnight_count"} <= _validate(case, plan)
    repaired = repair_draft(plan, requirements)
    assert repaired.days[1].overnight_location == original_stay
    assert repaired.days[1].accommodation == day.accommodation
    assert repaired.trip_overview is not None and repaired.trip_overview.overnight_stays == 3
    assert not validate_itinerary(repaired, requirements).errors
    for area in (None, "Different city"):
        uncertain = plan.model_copy(deep=True)
        assert uncertain.days[1].accommodation is not None
        uncertain.days[1].accommodation.area = area
        outcome = repair_draft(uncertain, requirements)
        assert outcome.days[1].overnight_location is None
        assert "overnight_missing" in _validate(case, outcome)
    day.accommodation = None
    assert "overnight_missing" in _validate(case, repair_draft(plan, requirements))


async def test_reported_failure_pattern_retains_all_issues_and_attempt_statuses(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    case = EvaluationCase(
        "request-e3eda-synthetic",
        TravelRequirementsInput(
            starting_location="Origin",
            destinations=["Almaty, Kazakhstan"],
            traveller_count=1,
            trip_duration_days=9,
        ),
        (Place("Almaty, Kazakhstan", "Almaty", "city"),),
        "draft",
        False,
    )
    plan = fixture_itinerary(case)
    destination = plan.destinations[0]
    destination.request_ref = "req-1"
    destination.recognized_name = destination.city = "Astana"
    destination.region, destination.country = None, "Kazakhstan"
    for day_index in (1, 7):
        plan.days[day_index].overnight_location = None
        plan.days[day_index].accommodation = None
    for day_index in (0, 1, 7, 8):
        plan.days[day_index].activities[0].estimated_duration_minutes += 10
    # Conflicting duration and clocks are synthetic evidence, not recovered live values.
    for day_index in (1, 7):
        leg = plan.days[day_index].activities[0]
        leg.activity_type = "transportation"
        leg.name = "Indicative transfer"
        leg.estimated_duration_minutes = 1500
        leg.timing = ActivityTiming(
            end_day_offset=0, start_utc_offset_minutes=300, end_utc_offset_minutes=300
        )
    caplog.set_level(logging.INFO, logger="smart_itinerary")
    provider, calls = _sdk_script(
        monkeypatch,
        (200, _candidate(plan.model_dump_json())),
        (502, {"error": {"code": 502, "message": "private-upstream-first"}}),
        (503, {"error": {"code": 503, "message": "private-upstream-last"}}),
    )
    try:
        response = await _post(case, provider)
    finally:
        await provider.aclose()
    assert response.status_code == 503, response.text
    assert len(calls) == 3
    body = response.json()
    assert body["error"]["code"] == "ai_unavailable"
    assert body["generation"]["provider_attempt_count"] == 3
    assert body["generation"]["correction_count"] == 1
    assert [
        (i["code"], i["path"]) for i in body["validation"]["issues"] if i["severity"] == "error"
    ] == [
        ("destination_label_unresolved", ["normalized_requirements", "destinations", 0]),
        ("overnight_missing", ["days", 1, "overnight_location"]),
        ("overnight_missing", ["days", 7, "overnight_location"]),
        ("overnight_count", ["trip_overview", "overnight_stays"]),
    ]
    corrected = json.loads(calls[1]["contents"][0]["parts"][0]["text"])
    guidance = corrected["correction_guidance"]
    assert [g["day_number"] for g in guidance if g["issue_type"] == "overnight_missing"] == [2, 8]
    assert any(g["issue_type"] == "overnight_count" for g in guidance)
    for g in guidance:
        if g["issue_type"] == "overnight_missing":
            assert any(
                leg["original_duration_minutes"] == 1500 for leg in g["original_transportation"]
            )
    assert "copy the requested label" in next(
        g["required_action"] for g in guidance if g["issue_type"] == "destination_label_unresolved"
    )
    events = [
        json.loads(record.message)
        for record in caplog.records
        if record.message.startswith('{"event": "ai_generation"')
    ]
    assert [
        [attempt["provider_status"] for attempt in event["attempt_outcomes"]] for event in events
    ] == [[200], [502, 503]]
    assert "private-upstream" not in caplog.text + response.text


@pytest.mark.parametrize(
    ("city", "country", "wrong_country"),
    [
        ("Almaty", "Kazakhstan", "Japan"),
        ("Kyoto", "Japan", "Kazakhstan"),
        ("Wellington", "New Zealand", "Australia"),
    ],
)
def test_qualified_recognized_city_still_rejects_conflicting_geography(
    city: str, country: str, wrong_country: str
) -> None:
    from app.itinerary.provenance import identity_matches

    destination = fixture_itinerary(CASE_BY_NAME["single-city"]).destinations[0]
    destination.city, destination.region, destination.country = city, None, country
    for recognized in (
        f"{city} {wrong_country}",
        f"{city}, {wrong_country}",
        f"{city} ({wrong_country})",
        f"{city} - {wrong_country}",
    ):
        destination.recognized_name = recognized
        assert not identity_matches(destination, f"{city}, {country}")
    destination.recognized_name = f"{city} {country}"
    assert not identity_matches(destination, f"{city}, {wrong_country}")
    assert not identity_matches(destination, wrong_country)


def test_explicit_lodging_metadata_does_not_replace_transit_or_discontinuous_route() -> None:
    case = CASE_BY_NAME["overnight"]
    plan = fixture_itinerary(case)
    day = plan.days[0]
    day.accommodation = AccommodationPlan(
        preference="auto", area=day.ending_location, requirements=[]
    )
    requirements = normalize_requirements(case.inputs).normalized_requirements
    repaired = repair_draft(plan, requirements)
    assert repaired.days[0].overnight_location is None
    assert repaired.days[0].accommodation is None
    case = CASE_BY_NAME["single-city"]
    plan = fixture_itinerary(case)
    day = plan.days[0]
    day.overnight_location = None
    plan.days[1].starting_location = "Different city"
    requirements = normalize_requirements(case.inputs).normalized_requirements
    assert repair_draft(plan, requirements).days[0].overnight_location is None


async def test_supported_metadata_reconciles_reported_issue_classes_in_one_provider_attempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = EvaluationCase(
        "supported-metadata",
        TravelRequirementsInput(
            starting_location="Origin",
            destinations=["Almaty, Kazakhstan"],
            traveller_count=1,
            trip_duration_days=9,
        ),
        (Place("Almaty, Kazakhstan", "Almaty", "city"),),
        "draft",
        False,
    )
    plan = fixture_itinerary(case)
    place = plan.destinations[0]
    place.recognized_name = "Almaty Kazakhstan"
    place.region, place.country = None, "Kazakhstan"
    for idx in (1, 7):
        assert plan.days[idx].accommodation is not None
        plan.days[idx].overnight_location = None
    provider, calls = _sdk_script(monkeypatch, (200, _candidate(plan.model_dump_json())))
    try:
        response = await _post(case, provider)
    finally:
        await provider.aclose()
    assert response.status_code == 200, response.text
    assert len(calls) == 1
    body = response.json()
    assert body["generation"]["correction_count"] == 0
    assert (
        body["validation"]["internal_consistency"]
        == body["validation"]["request_constraints"]
        == "passed"
    )
    assert body["itinerary"]["trip_overview"]["overnight_stays"] == 8
    assert all(body["itinerary"]["days"][idx]["overnight_location"] == "Almaty" for idx in (1, 7))


async def test_local_debug_returns_unrepaired_overlap_and_wire_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = CASE_BY_NAME["overnight"]
    plan = fixture_itinerary(case)
    visit = plan.days[1].activities[0]
    visit.estimated_start_time = "05:30"
    visit.estimated_end_time = "07:00"
    visit.estimated_duration_minutes = 90
    plan.trip_summary = "private-fixture-key"
    raw = plan.model_dump_json()
    provider, calls = _sdk_script(monkeypatch, (200, _candidate(raw)))
    app = create_app(
        Settings(
            _env_file=None,
            environment="development",
            ITINERARY_ACCESS_KEY="debug-test-history-key",
            GEMINI_API_KEY="private-fixture-key",
        )
    )
    app.state.ai_provider = provider
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as client:
            response = await client.post(
                "/api/v1/itineraries/debug",
                json=case.inputs.model_dump(mode="json"),
                headers={"X-Itinerary-Key": "debug-test-history-key"},
            )
    finally:
        await provider.aclose()
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["debug_only"] and body["provider_attempt_count"] == len(calls) == 1
    assert body["user_input"] == calls[0]["contents"][0]["parts"][0]["text"]
    assert body["system_instruction"] == calls[0]["systemInstruction"]["parts"][0]["text"]
    assert body["raw_response"] == raw.replace("private-fixture-key", "[redacted]")
    assert body["draft"]["days"][1]["activities"][0]["estimated_start_time"] == "05:30"
    assert any(
        issue["code"] == "activity_overlap" and issue["schedule"]["overlap_minutes"] == 30
        for issue in body["validation"]["issues"]
    )
    assert body["validation"]["internal_consistency"] == "failed"
    assert "private-fixture-key" not in response.text
    assert response.headers["cache-control"] == "private, no-store"


@pytest.mark.parametrize(
    ("status", "payload", "expected_error", "expected_raw"),
    [
        (503, {"error": {"code": 503, "message": "private-upstream"}}, "ai_unavailable", None),
        (200, _candidate("{ malformed"), "ai_invalid_output", "{ malformed"),
    ],
)
async def test_debug_exposes_prompt_on_provider_failure_without_retry(
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    payload: dict[str, Any],
    expected_error: str,
    expected_raw: str | None,
) -> None:
    case = CASE_BY_NAME["single-city"]
    provider, calls = _sdk_script(monkeypatch, (status, payload))
    app = create_app(
        Settings(
            _env_file=None, environment="development", ITINERARY_ACCESS_KEY="debug-test-history-key"
        )
    )
    app.state.ai_provider = provider
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as client:
            response = await client.post(
                "/api/v1/itineraries/debug",
                json=case.inputs.model_dump(mode="json"),
                headers={"X-Itinerary-Key": "debug-test-history-key"},
            )
    finally:
        await provider.aclose()
    assert response.status_code == 200
    body = response.json()
    assert body["error"]["code"] == expected_error
    assert body["raw_response"] == expected_raw
    assert body["user_input"] == calls[0]["contents"][0]["parts"][0]["text"]
    assert body["provider_attempt_count"] == len(calls) == 1
    assert "private-upstream" not in response.text


async def test_debug_requires_local_development_and_owner_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = CASE_BY_NAME["single-city"]
    provider, calls = _sdk_script(monkeypatch)
    try:
        for environment, headers, expected in (
            ("production", {"X-Itinerary-Key": "debug-test-history-key"}, 404),
            ("development", {}, 403),
            (
                "development",
                {"X-Itinerary-Key": "debug-test-history-key", "X-Forwarded-For": "127.0.0.1"},
                404,
            ),
        ):
            app = create_app(
                Settings(
                    _env_file=None,
                    environment=environment,
                    ITINERARY_ACCESS_KEY="debug-test-history-key",
                )
            )
            app.state.ai_provider = provider
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
            ) as client:
                result = await client.post(
                    "/api/v1/itineraries/debug",
                    json=case.inputs.model_dump(mode="json"),
                    headers=headers,
                )
            assert result.status_code == expected
    finally:
        await provider.aclose()
    assert not calls


async def test_midnight_evening_wrap_cruise_catalog_and_lodging_restore_succeed_single_pass() -> (
    None
):
    case = EvaluationCase(
        "nz-pass1-repair",
        TravelRequirementsInput(
            starting_location="Jamnagar, Gujarat, India",
            destinations=["New Zealand"],
            traveller_count=2,
            trip_duration_days=3,
        ),
        (Place("Queenstown, New Zealand", "Queenstown", "city"),),
        "draft",
        False,
    )
    plan = fixture_itinerary(case)
    assert plan.trip_overview is not None
    plan.destinations = [
        Destination(
            destination_id="dest-nz",
            request_ref="req-1",
            original_destination="New Zealand",
            recognized_name="New Zealand",
            destination_type="region",
            city=None,
            region=None,
            country="New Zealand",
            source="requested",
            mandatory=True,
            associated_attraction_ids=[],
            uncertainty=None,
            image_search=None,
        ),
        Destination(
            destination_id="city-zqn",
            original_destination=None,
            recognized_name="Queenstown",
            destination_type="city",
            city="Queenstown",
            region="Otago",
            country="New Zealand",
            source="discovered",
            mandatory=False,
            associated_attraction_ids=[],
            uncertainty=None,
            image_search=None,
        ),
    ]
    plan.days[0].ending_location = "Auckland, New Zealand"
    plan.days[0].overnight_location = None
    plan.days[0].accommodation = AccommodationPlan(
        preference="auto", area="Auckland CBD, Auckland", requirements=[]
    )
    plan.days[0].activities = [
        Activity(
            activity_id="d1-a1",
            activity_type="transportation",
            name="Indicative flight to Auckland",
            description="Long-haul hub flights; unverified schedules.",
            location="Jamnagar, Gujarat, India to Auckland, New Zealand",
            estimated_start_time="08:00",
            estimated_end_time="22:00",
            estimated_duration_minutes=450,
            mandatory=False,
            destination_id=None,
            assumptions=[],
            timing=ActivityTiming(
                end_day_offset=0, start_utc_offset_minutes=330, end_utc_offset_minutes=780
            ),
        )
    ]
    plan.days[1].starting_location = "Auckland, New Zealand"
    plan.days[1].ending_location = "Queenstown, New Zealand"
    plan.days[1].overnight_location = "Queenstown, New Zealand"
    plan.days[1].activities = [
        Activity(
            activity_id="d2-a1",
            activity_type="transportation",
            name="Flight to Queenstown",
            description="Domestic leg; unverified schedule.",
            location="Auckland, New Zealand to Queenstown, New Zealand",
            estimated_start_time="09:00",
            estimated_end_time="11:00",
            estimated_duration_minutes=120,
            mandatory=False,
            destination_id=None,
            assumptions=[],
        ),
        Activity(
            activity_id="d2-a2",
            activity_type="sightseeing",
            name="Cruise on Milford Sound",
            description="Scenic fjord excursion.",
            location="Milford Sound, New Zealand",
            estimated_start_time="13:00",
            estimated_end_time="15:00",
            estimated_duration_minutes=120,
            mandatory=False,
            destination_id="city-zqn",
            assumptions=[],
        ),
        Activity(
            activity_id="d2-a3",
            activity_type="leisure",
            name="Stargazing and late dinner",
            description="Late evening observatory walk.",
            location="Queenstown, New Zealand",
            estimated_start_time="21:00",
            estimated_end_time="00:30",
            estimated_duration_minutes=210,
            mandatory=False,
            destination_id=None,
            assumptions=[],
        ),
    ]
    plan.days[2].starting_location = "Queenstown, New Zealand"
    plan.days[2].ending_location = "Jamnagar, Gujarat, India"
    plan.days[2].activities = [
        Activity(
            activity_id="d3-a1",
            activity_type="transportation",
            name="Return flight to Jamnagar via hub",
            description="Return flight; unverified schedule.",
            location="Queenstown, New Zealand → Jamnagar, Gujarat, India",
            estimated_start_time="08:00",
            estimated_end_time="21:30",
            estimated_duration_minutes=1260,
            mandatory=False,
            destination_id=None,
            assumptions=[],
            timing=ActivityTiming(
                end_day_offset=0, start_utc_offset_minutes=780, end_utc_offset_minutes=330
            ),
        )
    ]
    plan.trip_overview.overnight_stays = 1

    provider = ScriptedProvider((plan, 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    assert len(provider.calls) == 1
    body = response.json()["itinerary"]
    assert body["days"][0]["overnight_location"] == "Auckland, New Zealand"
    assert body["trip_overview"]["overnight_stays"] == 2
    assert body["days"][1]["activities"][1]["destination_id"] == "visit-d2-a2"
    assert body["days"][1]["activities"][2]["estimated_end_time"] == "23:59"
    assert body["days"][1]["activities"][2]["estimated_duration_minutes"] == 179


def test_distant_country_aliases_and_subregions_resolve_safely() -> None:
    us_region = Destination(
        destination_id="region-us",
        request_ref="req-1",
        original_destination="US",
        recognized_name="United States",
        destination_type="region",
        city=None,
        region=None,
        country="United States",
        source="requested",
        mandatory=True,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    nyc_us = Destination(
        destination_id="city-nyc",
        request_ref="req-1",
        original_destination="New York, US",
        recognized_name="New York",
        destination_type="city",
        city="New York",
        region="New York",
        country="United States",
        source="requested",
        mandatory=True,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    european_russia = Destination(
        destination_id="region-ru",
        request_ref="req-1",
        original_destination="Russia",
        recognized_name="European Russia",
        destination_type="region",
        city=None,
        region="European Russia",
        country="Russian Federation",
        source="requested",
        mandatory=True,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    uk_region = Destination(
        destination_id="region-uk",
        request_ref="req-1",
        original_destination="UK",
        recognized_name="United Kingdom",
        destination_type="region",
        city=None,
        region=None,
        country="United Kingdom",
        source="requested",
        mandatory=True,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    northern_ireland = Destination(
        destination_id="region-ni",
        request_ref="req-1",
        original_destination="Ireland",
        recognized_name="Northern Ireland",
        destination_type="region",
        city=None,
        region="Northern Ireland",
        country="Ireland",
        source="requested",
        mandatory=True,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )

    assert identity_matches(us_region, "US") is True
    assert identity_matches(nyc_us, "New York, US") is True
    assert identity_matches(european_russia, "Russia") is True
    assert identity_matches(uk_region, "UK") is True
    assert identity_matches(northern_ireland, "Ireland") is False

    austin_tx = Destination(
        destination_id="city-atx",
        request_ref="req-1",
        original_destination="Austin, TX, U.S.A.",
        recognized_name="Austin",
        destination_type="city",
        city="Austin",
        region="Texas",
        country="United States",
        source="requested",
        mandatory=True,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    munich_bayern = Destination(
        destination_id="city-muc",
        request_ref="req-1",
        original_destination="Munich, Bavaria, Germany",
        recognized_name="Munich",
        destination_type="city",
        city="Munich",
        region="Bayern",
        country="Germany",
        source="requested",
        mandatory=True,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    portland_me = Destination(
        destination_id="city-pwm",
        request_ref="req-1",
        original_destination="Portland, ME, US",
        recognized_name="Portland",
        destination_type="city",
        city="Portland",
        region="Maine",
        country="United States",
        source="requested",
        mandatory=True,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    turkey = Destination(
        destination_id="region-tr",
        request_ref="req-1",
        original_destination="Turkey",
        recognized_name="Türkiye",
        destination_type="region",
        city=None,
        region=None,
        country="Republic of Türkiye",
        source="requested",
        mandatory=True,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    taiwan = Destination(
        destination_id="region-tw",
        request_ref="req-1",
        original_destination="China",
        recognized_name="Republic of China",
        destination_type="region",
        city=None,
        region=None,
        country="Taiwan",
        source="requested",
        mandatory=True,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    myanmar = Destination(
        destination_id="region-mm",
        request_ref="req-1",
        original_destination="Burma",
        recognized_name="Myanmar",
        destination_type="region",
        city=None,
        region=None,
        country="Myanmar",
        source="requested",
        mandatory=True,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    sweden = Destination(
        destination_id="region-se",
        request_ref="req-1",
        original_destination="Sweden",
        recognized_name="Konungariket Sverige",
        destination_type="region",
        city=None,
        region=None,
        country="Sweden",
        source="requested",
        mandatory=True,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    aotearoa = Destination(
        destination_id="region-nz",
        request_ref="req-1",
        original_destination="New Zealand",
        recognized_name="Aotearoa",
        destination_type="region",
        city=None,
        region=None,
        country="New Zealand",
        source="requested",
        mandatory=True,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )

    assert identity_matches(austin_tx, "Austin, TX, U.S.A.") is True
    assert identity_matches(nyc_us, "New York, CA") is False
    assert identity_matches(munich_bayern, "Munich, Bavaria, Germany") is True
    assert identity_matches(portland_me, "Portland, ME, US") is True
    assert identity_matches(portland_me, "Portland, Montenegro") is False
    assert identity_matches(turkey, "Turkey") is True
    assert identity_matches(taiwan, "China") is False
    assert identity_matches(myanmar, "Burma") is True
    assert identity_matches(sweden, "Sweden") is True
    assert identity_matches(aotearoa, "New Zealand") is True

    stockholm = Destination(
        destination_id="city-sto",
        request_ref="req-1",
        original_destination="Stockholm's",
        recognized_name="Stockholm",
        destination_type="city",
        city="Stockholm",
        region="Stockholm",
        country="Sweden",
        source="requested",
        mandatory=True,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    assert identity_matches(stockholm, "Stockholm's") is True


async def test_zero_elapsed_arrival_placeholder_removed_when_overnight_leg_covers_arrival() -> None:
    case = EvaluationCase(
        "jamnagar-nz-zero-arrival",
        TravelRequirementsInput(
            starting_location="Jamnagar, Gujarat, India",
            destinations=["Auckland, New Zealand"],
            traveller_count=1,
            trip_duration_days=3,
        ),
        (Place("Auckland, New Zealand", "Auckland", "city"),),
        "draft",
        False,
    )
    plan = fixture_itinerary(case)
    plan.destinations[0].request_ref = "req-1"
    plan.destinations[0].original_destination = "Auckland, New Zealand"
    plan.destinations[0].recognized_name = "Auckland"
    plan.destinations[0].destination_type = "city"
    plan.destinations[0].city = "Auckland"
    plan.destinations[0].region = "Auckland"
    plan.destinations[0].country = "New Zealand"
    sky = Destination(
        destination_id="attr-sky",
        original_destination=None,
        recognized_name="Sky Tower",
        destination_type="attraction",
        city="Auckland",
        region="Auckland",
        country="New Zealand",
        source="discovered",
        mandatory=False,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    plan.destinations.append(sky)
    plan.days[0].ending_location = "Auckland, New Zealand"
    plan.days[0].overnight_location = "Auckland, New Zealand"
    plan.days[0].activities = [
        Activity(
            activity_id="d1-a1",
            activity_type="transportation",
            name="Indicative hub flights to Auckland",
            description="Unverified connecting flights via hub; confirm airline schedules.",
            location="Jamnagar, Gujarat, India -> Auckland, New Zealand",
            estimated_start_time="08:00",
            estimated_end_time="22:00",
            estimated_duration_minutes=450,
            mandatory=False,
            destination_id=None,
            assumptions=[],
            timing=ActivityTiming(
                end_day_offset=0, start_utc_offset_minutes=330, end_utc_offset_minutes=720
            ),
        ),
        Activity(
            activity_id="d1-a2",
            activity_type="sightseeing",
            name="Visit Sky Tower",
            description="Evening viewpoint visit.",
            location="Sky Tower, Auckland, New Zealand",
            estimated_start_time="22:30",
            estimated_end_time="23:30",
            estimated_duration_minutes=60,
            mandatory=False,
            destination_id="attr-sky",
            assumptions=[],
        ),
    ]
    # Genuine overnight return flight: Day 2 22:00 UTC+12 to Day 3 22:00 UTC+05:30.
    plan.days[1].starting_location = "Auckland, New Zealand"
    plan.days[1].ending_location = "Jamnagar, Gujarat, India"
    plan.days[1].overnight_location = None
    plan.days[1].accommodation = None
    plan.days[1].activities = [
        Activity(
            activity_id="d2-a1",
            activity_type="transportation",
            name="Overnight return flight to Jamnagar via hub",
            description="Indicative return connecting flight; confirm schedule.",
            location="Auckland, New Zealand -> Jamnagar, Gujarat, India",
            estimated_start_time="22:00",
            estimated_end_time="22:00",
            estimated_duration_minutes=1830,
            mandatory=False,
            destination_id=None,
            assumptions=[],
            timing=ActivityTiming(
                end_day_offset=1, start_utc_offset_minutes=720, end_utc_offset_minutes=330
            ),
        ),
        Activity(
            activity_id="d2-a2",
            activity_type="leisure",
            name="Brief boarding gate check",
            description="Valid 1-minute ticket scan before boarding.",
            location="Auckland Airport",
            estimated_start_time="21:58",
            estimated_end_time="21:59",
            estimated_duration_minutes=1,
            mandatory=False,
            destination_id=None,
            assumptions=[],
        ),
    ]
    # Swap so chronological order is strictly valid (d2-a1 short check, d2-a2 overnight flight)
    plan.days[1].activities.reverse()
    plan.days[2].starting_location = "Jamnagar, Gujarat, India"
    plan.days[2].ending_location = "Jamnagar, Gujarat, India"
    plan.days[2].activities = [
        Activity(
            activity_id="d3-a1",
            activity_type="transportation",
            name="Arrive home in Jamnagar",
            description="End of journey arrival marker.",
            location="Jamnagar, Gujarat, India",
            estimated_start_time="22:00",
            estimated_end_time="22:00",
            estimated_duration_minutes=1,
            mandatory=False,
            destination_id=None,
            assumptions=[],
            timing=ActivityTiming(
                end_day_offset=0, start_utc_offset_minutes=330, end_utc_offset_minutes=330
            ),
        )
    ]
    assert plan.trip_overview is not None
    plan.trip_overview.overnight_stays = 1

    provider = ScriptedProvider((plan, 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    assert len(provider.calls) == 1
    body = response.json()["itinerary"]
    assert body["days"][1]["activities"][0]["estimated_duration_minutes"] == 1
    assert body["days"][1]["activities"][1]["estimated_duration_minutes"] == 1830
    assert body["days"][2]["activities"] == []


async def test_non_placeholder_zero_elapsed_activity_sends_exact_correction_guidance() -> None:
    case = EvaluationCase(
        "jamnagar-zero-meal",
        TravelRequirementsInput(
            starting_location="Jamnagar, Gujarat, India",
            destinations=["Auckland, New Zealand"],
            traveller_count=1,
            trip_duration_days=2,
        ),
        (Place("Auckland, New Zealand", "Auckland", "city"),),
        "draft",
        False,
    )
    bad = fixture_itinerary(case)
    bad.destinations[0].request_ref = "req-1"
    bad.destinations[0].original_destination = "Auckland, New Zealand"
    bad.destinations[0].recognized_name = "Auckland"
    bad.destinations[0].destination_type = "city"
    bad.destinations[0].city = "Auckland"
    bad.destinations[0].region = "Auckland"
    bad.destinations[0].country = "New Zealand"
    bad.days[0].activities = [
        Activity(
            activity_id="d1-a1",
            activity_type="transportation",
            name="Indicative hub flights to Auckland",
            description="Unverified connecting flights; confirm schedule.",
            location="Jamnagar, Gujarat, India -> Auckland, New Zealand",
            estimated_start_time="08:00",
            estimated_end_time="20:00",
            estimated_duration_minutes=720,
            mandatory=False,
            destination_id=None,
            assumptions=[],
        )
    ]
    bad.days[0].ending_location = "Auckland, New Zealand"
    bad.days[0].overnight_location = "Auckland, New Zealand"
    bad.days[1].starting_location = "Auckland, New Zealand"
    bad.days[1].ending_location = "Jamnagar, Gujarat, India"
    bad.days[1].activities = [
        Activity(
            activity_id="d2-a1",
            activity_type="meal",
            name="Late dinner at harbor bistro",
            description="Dinner before return flight.",
            location="Auckland, New Zealand",
            estimated_start_time="22:00",
            estimated_end_time="22:00",
            estimated_duration_minutes=1,
            mandatory=False,
            destination_id=None,
            assumptions=[],
        )
    ]
    fixed = bad.model_copy(deep=True)
    fixed.days[1].activities[0] = (
        fixed.days[1]
        .activities[0]
        .model_copy(
            update={
                "estimated_start_time": "20:00",
                "estimated_end_time": "21:00",
                "estimated_duration_minutes": 60,
            }
        )
    )
    fixed.days[1].activities.append(
        Activity(
            activity_id="d2-a2",
            activity_type="transportation",
            name="Return hub flight to Jamnagar",
            description="Indicative return connecting flight; confirm schedule.",
            location="Auckland, New Zealand -> Jamnagar, Gujarat, India",
            estimated_start_time="21:30",
            estimated_end_time="23:30",
            estimated_duration_minutes=120,
            mandatory=False,
            destination_id=None,
            assumptions=[],
        )
    )
    assert bad.trip_overview is not None and fixed.trip_overview is not None
    bad.trip_overview.overnight_stays = 1
    fixed.trip_overview.overnight_stays = 1

    provider = ScriptedProvider((bad, 1), (fixed, 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    assert len(provider.calls) == 2
    payload = json.loads(str(provider.calls[1][0]))
    guidance = payload.get("correction_guidance", [])
    assert any(
        entry.get("issue_type") == "zero_elapsed_activity_duration"
        and entry.get("path") == "days[1].activities[0]"
        and entry.get("stated_duration_minutes") == 1
        and entry.get("calculated_elapsed_minutes") == 0
        for entry in guidance
    )
    assert "Never emit 0-elapsed placeholder activities" in provider.instructions[1]


async def test_unverified_flight_claim_allows_negations_and_indicative_disclaimers() -> None:
    case = EvaluationCase(
        "jamnagar-us",
        TravelRequirementsInput(
            starting_location="Jamnagar, Gujarat, India",
            destinations=["US"],
            traveller_count=2,
            trip_duration_days=3,
        ),
        (Place("New York, United States", "New York", "city"),),
        "draft",
        False,
    )
    plan = fixture_itinerary(case)
    plan.destinations[0].request_ref = "req-1"
    plan.destinations[0].original_destination = "US"
    plan.destinations[0].recognized_name = "United States"
    plan.destinations[0].destination_type = "region"
    plan.destinations[0].city = None
    plan.destinations[0].region = None
    plan.destinations[0].country = "United States"
    statue = Destination(
        destination_id="attr-statue",
        original_destination=None,
        recognized_name="Statue of Liberty",
        destination_type="attraction",
        city="New York",
        region="New York",
        country="United States",
        source="discovered",
        mandatory=False,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    plan.destinations.append(statue)
    plan.days[0].activities = [
        Activity(
            activity_id="d1-a1",
            activity_type="transportation",
            name="Hub flight from Mumbai or Delhi to New York",
            description=(
                "Jamnagar lacks direct international flights; travel via an Indian hub "
                "using an indicative direct flight (unverified schedule; confirm availability)."
            ),
            location="Jamnagar, Gujarat, India -> New York, United States",
            estimated_start_time="10:00",
            estimated_end_time="22:00",
            estimated_duration_minutes=1290,
            mandatory=False,
            destination_id=None,
            assumptions=[],
            timing=ActivityTiming(
                end_day_offset=0, start_utc_offset_minutes=330, end_utc_offset_minutes=-240
            ),
        )
    ]
    plan.days[0].ending_location = "New York, United States"
    plan.days[0].overnight_location = "New York, United States"
    plan.days[1].starting_location = "New York, United States"
    plan.days[1].ending_location = "New York, United States"
    plan.days[1].overnight_location = "New York, United States"
    plan.days[1].activities = [
        Activity(
            activity_id="d2-a1",
            activity_type="sightseeing",
            name="Visit Statue of Liberty",
            description="Harbor ferry and monument visit.",
            location="Statue of Liberty, New York, United States",
            estimated_start_time="09:00",
            estimated_end_time="12:00",
            estimated_duration_minutes=180,
            mandatory=False,
            destination_id="attr-statue",
            assumptions=[],
        )
    ]
    plan.days[2].starting_location = "New York, United States"
    plan.days[2].ending_location = "Jamnagar, Gujarat, India"
    plan.days[2].activities = [
        Activity(
            activity_id="d3-a1",
            activity_type="transportation",
            name="Return hub flight to Jamnagar",
            description="Indicative return connecting flight; confirm airline schedules.",
            location="New York, United States -> Jamnagar, Gujarat, India",
            estimated_start_time="08:00",
            estimated_end_time="23:00",
            estimated_duration_minutes=330,
            mandatory=False,
            destination_id=None,
            assumptions=[],
            timing=ActivityTiming(
                end_day_offset=0, start_utc_offset_minutes=-240, end_utc_offset_minutes=330
            ),
        )
    ]
    assert plan.trip_overview is not None
    plan.trip_overview.overnight_stays = 2

    provider = ScriptedProvider((plan, 1))
    response = await _post(case, provider)
    assert response.status_code == 200, response.text
    assert len(provider.calls) == 1
