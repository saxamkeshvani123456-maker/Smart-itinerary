import asyncio
import json
import logging
from collections import deque
from datetime import date

import httpx
import pytest
from pydantic import BaseModel

from app.ai.errors import AIProviderError, Failure
from app.ai.gemini import GeminiProvider
from app.ai.provider import GenerationOptions, GenerationResult, TokenUsage
from app.core.config import Settings
from app.itinerary.evaluate import FixtureProvider, evaluate_case
from app.itinerary.evaluation_cases import CASES, EvaluationCase, fixture_itinerary
from app.itinerary.generation_profile import ItineraryGenerationProfile
from app.itinerary.provenance import reconcile_provenance
from app.itinerary.schemas import AccommodationPlan, ActivityTiming, Destination, ItineraryResult
from app.itinerary.service import ItineraryGenerationError, ItineraryGenerationService
from app.itinerary.validation import validate_itinerary
from app.main import create_app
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

    async def generate_structured[T: BaseModel](
        self,
        *,
        system_instruction: str,
        user_input: str | BaseModel,
        response_schema: type[T],
        options: GenerationOptions | None = None,
    ) -> GenerationResult[T]:
        self.calls.append((user_input, options))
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
    assert data["generation"]["prompt_version"] == "itinerary-v1.2.0"
    assert data["generation"]["provider_attempt_count"] == 3
    assert data["generation"]["correction_count"] == 1
    assert data["generation"]["token_usage"]["total_tokens"] == 60
    assert data["generation"]["token_usage_complete"] is False
    assert data["itinerary"]["trip_overview"]["traveller_count"] == 2
    first, second = provider.calls
    assert first[1] is not None and second[1] is not None
    assert first[1].max_output_tokens == 16384
    assert first[1].attempt_timeout_seconds == 70
    assert first[1].max_retries == 1 and second[1].max_retries == 0
    assert second[1].overall_timeout_seconds < first[1].overall_timeout_seconds <= 90
    assert isinstance(second[0], str)
    correction = json.loads(second[0])
    assert correction["requirements"]["traveller_count"] == 2
    assert correction["issues"][0]["code"] == "traveller_count"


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
        (3, 4096, 25, 35),
        (5, 8192, 45, 60),
        (10, 16384, 70, 90),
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


async def test_generation_deadline_also_cancels_correction(monkeypatch: pytest.MonkeyPatch) -> None:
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
    assert correction_started and cancelled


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
