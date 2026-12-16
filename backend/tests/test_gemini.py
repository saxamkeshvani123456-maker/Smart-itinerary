import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from google import genai
from google.genai import types

from app.ai.diagnose import DiagnosticOutput, diagnose
from app.ai.errors import AIProviderError, Failure
from app.ai.gemini import GeminiProvider
from app.ai.provider import GenerationOptions, GenerationResult
from app.core.config import Settings
from app.main import create_app
from app.travel.schemas import TravelRequirementsInput
from app.travel.service import normalize_requirements

pytestmark = pytest.mark.anyio
SECRET = "private-test-key"
PROMPT = "Private travel instructions"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("GEMINI_API_KEY", SECRET)
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("GEMINI_MAX_RETRIES", "2")
    monkeypatch.setenv("GEMINI_TIMEOUT_SECONDS", "20")
    monkeypatch.setenv("GEMINI_MAX_OUTPUT_TOKENS", "512")
    monkeypatch.setattr("app.ai.gemini.uniform", lambda _low, _high: 0)
    return Settings(_env_file=None)


@asynccontextmanager
async def mocked_provider(
    settings: Settings,
    handler: Callable[[httpx.Request], httpx.Response]
    | Callable[[httpx.Request], Coroutine[None, None, httpx.Response]],
) -> AsyncIterator[GeminiProvider]:
    provider = GeminiProvider(settings)
    transport = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider._http = transport
    try:
        yield provider
    finally:
        await provider.aclose()
    assert transport.is_closed


def completion(text: str = '{"status":"ok"}', *, finish: str = "STOP") -> dict[str, object]:
    return {
        "candidates": [
            {
                "finishReason": finish,
                "content": {"role": "model", "parts": [{"text": text}]},
            }
        ]
    }


def error_reply(status: int, *, details: list[dict[str, object]] | None = None) -> httpx.Response:
    return httpx.Response(
        status, json={"error": {"code": status, "message": SECRET, "details": details or []}}
    )


async def generate(provider: GeminiProvider) -> GenerationResult[DiagnosticOutput]:
    return await provider.generate_structured(
        system_instruction="Return an ok status.",
        user_input=PROMPT,
        response_schema=DiagnosticOutput,
    )


async def test_structured_generation_passes_normalized_input_and_tracks_usage(
    settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    calls: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        response = completion() | {"usageMetadata": {"promptTokenCount": 17, "totalTokenCount": 21}}
        return httpx.Response(200, json=response)

    normal = normalize_requirements(
        TravelRequirementsInput(
            starting_location="Kyoto",
            destinations=["Nara", "Nara"],
            traveller_count=2,
            special_instructions=PROMPT,
        )
    ).normalized_requirements
    caplog.set_level(logging.INFO, logger="smart_itinerary.ai")
    async with mocked_provider(settings, respond) as provider:
        result = await provider.generate_structured(
            system_instruction="Return an ok status.",
            user_input=normal,
            response_schema=DiagnosticOutput,
        )
        await generate(provider)
        assert provider._client is not None

    assert len(calls) == 2
    request = calls[0]
    assert request.url.host == "generativelanguage.googleapis.com"
    assert request.url.path == "/v1beta/models/gemini-3.5-flash-lite:generateContent"
    assert request.headers["x-goog-api-key"] == SECRET
    assert SECRET not in str(request.url)
    body = json.loads(request.content)
    assert body["systemInstruction"]["parts"][0]["text"] == "Return an ok status."
    assert json.loads(body["contents"][0]["parts"][0]["text"]) == normal.model_dump(
        mode="json", exclude_none=True
    )
    config = body["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert config["responseJsonSchema"]["required"] == ["status"]
    assert config["maxOutputTokens"] == 512
    assert result.output.status == "ok"
    assert result.attempts == 1
    assert result.usage is not None
    assert (result.usage.input_tokens, result.usage.output_tokens, result.usage.total_tokens) == (
        17,
        None,
        21,
    )
    events = [json.loads(record.message) for record in caplog.records]
    assert events[0]["usage"] == {"input_tokens": 17, "total_tokens": 21}
    assert events[0]["provider_status"] == 200
    assert events[0]["model"] == settings.gemini_model
    assert events[0]["attempts"] == 1
    assert events[0]["duration_ms"] >= 0
    assert PROMPT not in caplog.text and SECRET not in caplog.text


@pytest.mark.parametrize(
    ("status", "details", "code"),
    [
        (400, [{"reason": "API_KEY_INVALID"}], "ai_authentication_failed"),
        (401, [], "ai_authentication_failed"),
        (403, [], "ai_authentication_failed"),
        (404, [], "ai_model_unavailable"),
        (400, [], "ai_request_rejected"),
    ],
)
async def test_permanent_provider_failures_are_sanitized_and_never_retried(
    settings: Settings,
    status: int,
    details: list[dict[str, object]],
    code: str,
) -> None:
    attempts = 0

    def respond(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return error_reply(status, details=details)

    async with mocked_provider(settings, respond) as provider:
        with pytest.raises(AIProviderError) as error:
            await generate(provider)
    assert attempts == 1
    assert error.value.code == code
    assert SECRET not in str(error.value)


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("GEMINI_API_KEY", " ", "ai_not_configured"),
        ("GEMINI_MODEL", "invalid/model", "ai_model_unavailable"),
    ],
)
async def test_invalid_local_configuration_never_initializes_sdk(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    field: str,
    value: str,
    code: str,
) -> None:
    monkeypatch.setenv(field, value)
    provider = GeminiProvider(Settings(_env_file=None))
    try:
        with pytest.raises(AIProviderError) as error:
            await generate(provider)
        assert error.value.code == code
        assert provider._client is None
        assert provider._http is None
    finally:
        await provider.aclose()


@pytest.mark.parametrize("level", [None, "", "LOW"])
async def test_optional_thinking_level_serializes_through_sdk(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    level: str | None,
) -> None:
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash")
    if level is None:
        monkeypatch.delenv("GEMINI_THINKING_LEVEL", raising=False)
    else:
        monkeypatch.setenv("GEMINI_THINKING_LEVEL", level)

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/gemini-3.5-flash:generateContent")
        config = json.loads(request.content)["generationConfig"]
        if level:
            if config.get("thinkingConfig") != {"thinking_level": "LOW"}:
                pytest.fail(f"Unexpected thinking config: {config.get('thinkingConfig')!r}")
        else:
            assert "thinkingConfig" not in config
        return httpx.Response(200, json=completion())

    async with mocked_provider(Settings(_env_file=None), respond) as provider:
        assert (await generate(provider)).attempts == 1


@pytest.mark.parametrize("transient", [429, 500, 503, 504, "network", "timeout"])
async def test_transient_failures_can_recover(settings: Settings, transient: int | str) -> None:
    attempts = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            if transient == "network":
                raise httpx.ConnectError(SECRET, request=request)
            if transient == "timeout":
                raise httpx.ReadTimeout(SECRET, request=request)
            assert isinstance(transient, int)
            return error_reply(transient)
        return httpx.Response(200, json=completion())

    async with mocked_provider(settings, respond) as provider:
        result = await generate(provider)
    assert result.attempts == attempts == 2
    assert result.usage is None


async def test_retry_limit_counts_real_sdk_http_requests(settings: Settings) -> None:
    attempts = 0

    def respond(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return error_reply(503)

    async with mocked_provider(settings, respond) as provider:
        with pytest.raises(AIProviderError) as error:
            await generate(provider)
    assert error.value.code == "ai_unavailable"
    assert attempts == 3


@pytest.mark.parametrize("hint", ["header", "rich_error"])
async def test_retry_guidance_beyond_deadline_prevents_another_request(
    settings: Settings,
    hint: str,
) -> None:
    attempts = 0

    def respond(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if hint == "header":
            return httpx.Response(429, headers={"Retry-After": "90"}, json={"error": {}})
        return error_reply(
            429,
            details=[{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "90s"}],
        )

    async with mocked_provider(settings, respond) as provider:
        with pytest.raises(AIProviderError) as error:
            await generate(provider)
    assert error.value.code == "ai_rate_limited"
    assert attempts == 1


async def test_overall_deadline_cancels_inflight_request(settings: Settings) -> None:
    attempts = 0
    cancelled = False

    async def respond(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts, cancelled
        attempts += 1
        try:
            await asyncio.Event().wait()
        finally:
            cancelled = True
        raise AssertionError("Request must be cancelled.")

    settings.gemini_timeout_seconds = 0.5
    async with mocked_provider(settings, respond) as provider:
        provider._get_client()
        with pytest.raises(AIProviderError) as error:
            await generate(provider)
    assert error.value.code == "ai_timeout"
    assert attempts == 1
    assert cancelled


@pytest.mark.parametrize(
    ("payload", "code"),
    [
        (completion("malformed JSON"), "ai_invalid_output"),
        (completion("{}"), "ai_invalid_output"),
        (completion('{"status":123}'), "ai_invalid_output"),
        (completion('{"status":"ok","extra":1}'), "ai_invalid_output"),
        (completion(" "), "ai_empty_output"),
        ({"candidates": []}, "ai_empty_output"),
        (completion(finish="MAX_TOKENS"), "ai_truncated_output"),
        (completion(finish="SAFETY"), "ai_blocked_output"),
        ({"promptFeedback": {"blockReason": "SAFETY"}}, "ai_blocked_output"),
    ],
)
async def test_invalid_output_is_never_successful_or_retried(
    settings: Settings,
    payload: dict[str, object],
    code: str,
) -> None:
    attempts = 0

    def respond(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(200, json=payload)

    async with mocked_provider(settings, respond) as provider:
        with pytest.raises(AIProviderError) as error:
            await generate(provider)
    assert error.value.code == code
    assert attempts == 1


async def test_lifespan_needs_no_key_and_uses_request_id_for_provider_errors(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", " ")
    app = create_app(Settings(_env_file=None))

    @app.get("/test-provider")
    async def call_provider() -> None:
        await generate(app.state.ai_provider)

    caplog.set_level(logging.INFO, logger="smart_itinerary.ai")
    async with app.router.lifespan_context(app):
        provider: GeminiProvider = app.state.ai_provider
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            for path in ("/health", "/api/v1/status", "/docs", "/openapi.json"):
                assert (await client.get(path)).status_code == 200
            response = await client.get("/test-provider")
        assert provider._client is None
        assert response.status_code == 503
        assert response.json()["request_id"] == response.headers["X-Request-ID"]
        assert response.json()["error"]["code"] == "ai_not_configured"
        event = next(record for record in caplog.records if record.name == "smart_itinerary.ai")
        assert json.loads(event.message)["request_id"] == response.headers["X-Request-ID"]
    assert provider._closed


async def test_lifespan_closes_initialized_provider(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    transport = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _request: httpx.Response(200, json=completion()))
    )
    provider = GeminiProvider(settings)
    provider._http = transport
    monkeypatch.setattr("app.main.GeminiProvider", lambda _settings: provider)
    app: FastAPI = create_app(settings)
    async with app.router.lifespan_context(app):
        assert app.state.ai_provider is provider
        assert provider._client is None
        assert await generate(provider)
        assert not transport.is_closed
    assert transport.is_closed


async def test_diagnostic_missing_key_reports_safe_nonzero_exit(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", " ")
    assert await diagnose() == 1
    report = json.loads(capsys.readouterr().err)
    assert report["error"]["code"] == "ai_not_configured"
    assert report["request_id"]


async def test_diagnostic_success_reports_only_available_usage(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["contents"][0]["parts"][0]["text"] == "Report status ok."
        return httpx.Response(200, json=completion() | {"usageMetadata": {"promptTokenCount": 9}})

    async with mocked_provider(settings, respond) as provider:
        monkeypatch.setattr("app.ai.diagnose.GeminiProvider", lambda _settings: provider)
        assert await diagnose() == 0
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert report["status"] == "ok"
    assert report["model"] == settings.gemini_model
    assert report["usage"] == {"input_tokens": 9}
    assert report["attempts"] == 1
    assert SECRET not in captured.out
    assert not captured.err


def test_gemini_dotenv_key_is_redacted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(f"GEMINI_API_KEY={SECRET}\n", encoding="utf-8")
    config = Settings(_env_file=env_file)
    assert config.gemini_api_key is not None
    assert config.gemini_api_key.get_secret_value() == SECRET
    assert SECRET not in repr(config)
    assert "gemini_api_key" not in config.model_dump()


async def test_provider_recomputes_attempt_timeout_after_retry(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    limits: list[float] = []

    async def attempt(
        self: GeminiProvider,
        client: genai.Client,
        model: str,
        prompt: str,
        config: types.GenerateContentConfig,
        attempt_timeout_seconds: float,
    ) -> types.GenerateContentResponse:
        limits.append(attempt_timeout_seconds)
        if len(limits) == 1:
            await asyncio.sleep(0.02)
        raise AIProviderError(Failure.TIMEOUT, retryable=True)

    provider = GeminiProvider(settings)
    monkeypatch.setattr(GeminiProvider, "_generate_once", attempt)
    try:
        with pytest.raises(AIProviderError) as raised:
            await provider.generate_structured(
                system_instruction="Return an ok status.",
                user_input=PROMPT,
                response_schema=DiagnosticOutput,
                options=GenerationOptions(512, 10, 1, 1),
            )
    finally:
        await provider.aclose()
    assert len(limits) == raised.value.attempts == 2
    assert 0 < limits[1] < limits[0] <= 1
    assert raised.value.timeout_stage == "provider attempt"


async def test_quota_hint_preserves_429_when_next_attempt_would_be_starved(
    settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    attempts = 0

    def respond(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return error_reply(
            429,
            details=[
                {
                    "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                    "violations": [
                        {"quotaId": SECRET, "description": PROMPT},
                    ],
                },
                {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "15s"},
            ],
        )

    caplog.set_level(logging.INFO, logger="smart_itinerary.ai")
    async with mocked_provider(settings, respond) as provider:
        with pytest.raises(AIProviderError) as error:
            await generate(provider)
    assert attempts == error.value.attempts == 1
    assert error.value.code == "ai_rate_limited"
    event = json.loads(caplog.records[-1].message)
    assert event["failure_kind"] == "upstream_quota"
    assert event["retry_after_seconds"] == 15
    assert event["retry_skipped"] == "insufficient_remaining_budget"
    assert event["upstream_status"] == 429
    assert 0 <= event["last_attempt_ms"] <= event["duration_ms"]
    assert SECRET not in caplog.text and PROMPT not in caplog.text


async def test_quota_hint_allows_retry_with_sufficient_attempt_budget(settings: Settings) -> None:
    attempts = 0

    def respond(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return error_reply(
                429,
                details=[
                    {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "0.01s"}
                ],
            )
        return httpx.Response(200, json=completion())

    async with mocked_provider(settings, respond) as provider:
        assert (await generate(provider)).attempts == 2
    assert attempts == 2


@pytest.mark.parametrize(
    ("failure", "kind", "status"),
    [
        (httpx.ConnectTimeout, "connect_timeout", None),
        (httpx.ReadTimeout, "read_timeout", None),
        (None, "upstream_http", 503),
    ],
)
async def test_diagnostic_failure_reports_sanitized_timing(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    failure: type[httpx.TimeoutException] | None,
    kind: str,
    status: int | None,
) -> None:
    settings.gemini_max_retries = 0

    def respond(request: httpx.Request) -> httpx.Response:
        if failure:
            raise failure(SECRET, request=request)
        return error_reply(503)

    async with mocked_provider(settings, respond) as provider:
        monkeypatch.setattr("app.ai.diagnose.GeminiProvider", lambda _settings: provider)
        assert await diagnose() == 1
    output = capsys.readouterr().err
    report = json.loads(output)
    assert report["failure_kind"] == kind
    assert report.get("upstream_status") == status
    assert report["attempts"] == 1
    assert 0 <= report["last_attempt_ms"] <= report["duration_ms"]
    assert SECRET not in output and PROMPT not in output
