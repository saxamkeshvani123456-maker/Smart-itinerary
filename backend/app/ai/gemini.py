import asyncio
import json
import logging
import re
from dataclasses import asdict
from random import uniform

import httpx
from google import genai
from google.genai import types
from google.genai.errors import APIError
from pydantic import BaseModel

from app.ai.errors import AIProviderError, Failure, translate_gemini_error
from app.ai.output_diagnostics import OutputDiagnostics
from app.ai.parsing import candidate_text, extract_usage, parse_output
from app.ai.provider import GenerationOptions, GenerationResult, TokenUsage
from app.core.config import Settings
from app.core.observability import current_request_id

logger = logging.getLogger("smart_itinerary.ai")
MODEL_ID = re.compile(r"(?:models/)?gemini-[a-z0-9][a-z0-9.-]{0,100}")
ATTEMPT_TIMEOUT_SECONDS = 10


class GeminiProvider:
    """Own one lazily opened SDK client for this application's lifespan."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: genai.Client | None = None
        self._http: httpx.AsyncClient | None = None
        self._closed = False

    def _get_client(self) -> genai.Client:
        if self._closed:
            raise AIProviderError(Failure.NOT_CONFIGURED)
        if self._client is None:
            secret = self._settings.gemini_api_key
            if secret is None or not secret.get_secret_value():
                raise AIProviderError(Failure.NOT_CONFIGURED)
            try:
                if self._http is None:
                    self._http = httpx.AsyncClient(follow_redirects=False)
                self._client = genai.Client(
                    api_key=secret.get_secret_value(),
                    enterprise=False,
                    http_options=types.HttpOptions(
                        base_url="https://generativelanguage.googleapis.com",
                        api_version="v1beta",
                        httpx_async_client=self._http,
                        retry_options=types.HttpRetryOptions(attempts=1),
                    ),
                )
            except Exception:
                raise AIProviderError(Failure.NOT_CONFIGURED) from None
        return self._client

    async def aclose(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if self._client is not None:
                try:
                    await self._client.aio.aclose()
                finally:
                    self._client.close()
        finally:
            if self._http is not None:
                await self._http.aclose()

    async def _generate_once(
        self,
        client: genai.Client,
        model: str,
        prompt: str,
        config: types.GenerateContentConfig,
        attempt_timeout_seconds: float,
    ) -> types.GenerateContentResponse:
        try:
            async with asyncio.timeout(attempt_timeout_seconds):
                return await client.aio.models.generate_content(
                    model=model, contents=prompt, config=config
                )
        except APIError as exc:
            raise translate_gemini_error(exc) from None
        except TimeoutError:
            raise AIProviderError(
                Failure.TIMEOUT,
                retryable=True,
                failure_kind="attempt_deadline",
            ) from None
        except httpx.TimeoutException as exc:
            kind = (
                "connect_timeout"
                if isinstance(exc, httpx.ConnectTimeout)
                else "read_timeout"
                if isinstance(exc, httpx.ReadTimeout)
                else "write_timeout"
                if isinstance(exc, httpx.WriteTimeout)
                else "pool_timeout"
                if isinstance(exc, httpx.PoolTimeout)
                else "transport_timeout"
            )
            raise AIProviderError(Failure.TIMEOUT, retryable=True, failure_kind=kind) from None
        except (httpx.NetworkError, httpx.RemoteProtocolError, httpx.ProxyError) as exc:
            kind = (
                "proxy_error"
                if isinstance(exc, httpx.ProxyError)
                else "connect_error"
                if isinstance(exc, httpx.ConnectError)
                else "transport_error"
            )
            raise AIProviderError(Failure.UNAVAILABLE, retryable=True, failure_kind=kind) from None
        except (ValueError, httpx.DecodingError):
            raise AIProviderError(
                Failure.INVALID, diagnostics=OutputDiagnostics(category="provider_response")
            ) from None
        except Exception:
            # SDK exception messages may include request or response data.
            raise AIProviderError(Failure.REJECTED) from None

    async def generate_structured[T: BaseModel](
        self,
        *,
        system_instruction: str,
        user_input: str | BaseModel,
        response_schema: type[T],
        options: GenerationOptions | None = None,
    ) -> GenerationResult[T]:
        limits = options or GenerationOptions(
            max_output_tokens=self._settings.gemini_max_output_tokens,
            attempt_timeout_seconds=ATTEMPT_TIMEOUT_SECONDS,
            overall_timeout_seconds=self._settings.gemini_timeout_seconds,
            max_retries=self._settings.gemini_max_retries,
        )
        loop = asyncio.get_running_loop()
        started = loop.time()
        deadline = started + limits.overall_timeout_seconds
        model = self._settings.gemini_model.strip()
        secret = self._settings.gemini_api_key
        safe_model = MODEL_ID.fullmatch(model) is not None and not (
            secret and secret.get_secret_value() in model
        )
        attempts = 0
        attempt_outcomes: list[dict[str, object]] = []
        provider_status = None
        usage = None
        status = "failed"
        error: AIProviderError | None = None
        attempt_started: float | None = None
        last_attempt_ms: float | None = None
        phase = "provider setup"
        try:
            async with asyncio.timeout_at(deadline):
                if not safe_model:
                    raise AIProviderError(Failure.MODEL)
                client = self._get_client()
                prompt = (
                    user_input.model_dump_json(exclude_none=True)
                    if isinstance(user_input, BaseModel)
                    else user_input
                )
                config = types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    response_mime_type="application/json",
                    response_json_schema=response_schema.model_json_schema(),
                    max_output_tokens=limits.max_output_tokens,
                    thinking_config=(
                        types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)
                        if self._settings.gemini_thinking_level == "LOW"
                        else None
                    ),
                )
                for attempt in range(1, limits.max_retries + 2):
                    remaining = deadline - loop.time()
                    if remaining <= 0:
                        raise TimeoutError
                    phase = "provider attempt"
                    attempts = attempt
                    provider_status = None
                    attempt_started = loop.time()
                    try:
                        response = await self._generate_once(
                            client,
                            model,
                            prompt,
                            config,
                            min(limits.attempt_timeout_seconds, remaining),
                        )
                    except AIProviderError as exc:
                        last_attempt_ms = round((loop.time() - attempt_started) * 1000, 2)
                        attempt_started = None
                        provider_status = exc.upstream_status
                        attempt_outcomes.append(
                            {
                                "attempt": attempt,
                                "provider_status": provider_status,
                                "status": exc.code,
                                "retryable": exc.retryable,
                                "duration_ms": last_attempt_ms,
                            }
                        )
                        if not exc.retryable or attempt > limits.max_retries:
                            raise
                        delay = max(
                            exc.retry_after or 0, uniform(0, min(4, 0.5 * 2 ** (attempt - 1)))
                        )
                        remaining = deadline - loop.time()
                        # A quota-advised wait must leave time for the next configured attempt.
                        quota_wait = exc.code == "ai_rate_limited" and (exc.retry_after or 0) > 0
                        if delay >= remaining or (
                            quota_wait and remaining - delay < limits.attempt_timeout_seconds
                        ):
                            exc.retry_skipped = "insufficient_remaining_budget"
                            raise
                        phase = "retry backoff"
                        await asyncio.sleep(delay)
                    else:
                        last_attempt_ms = round((loop.time() - attempt_started) * 1000, 2)
                        attempt_started = None
                        provider_status = 200
                        attempt_outcomes.append(
                            {
                                "attempt": attempt,
                                "provider_status": 200,
                                "status": "response_received",
                                "duration_ms": last_attempt_ms,
                            }
                        )
                        phase = "provider response validation"
                        usage = extract_usage(response)
                        if limits.capture_response is not None:
                            limits.capture_response(candidate_text(response))
                        output = parse_output(response, response_schema, limits.prepare_output)
                        if loop.time() >= deadline:
                            raise TimeoutError
                        status = "ok"
                        return GenerationResult(
                            output, model, usage, attempts, round((loop.time() - started) * 1000, 2)
                        )
            raise AssertionError("The bounded generation loop must return or raise.")
        except TimeoutError:
            error = AIProviderError(Failure.TIMEOUT, failure_kind="overall_deadline")
            error.timeout_stage = phase
            error.attempts, error.usage = attempts, usage
            error.model = model if safe_model else None
            status = error.code
            raise error from None
        except AIProviderError as exc:
            error = exc
            if exc.code == "ai_timeout":
                exc.timeout_stage = phase
            exc.attempts, exc.usage = attempts, usage
            exc.model = model if safe_model else None
            status = exc.code
            raise
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        finally:
            duration_ms = round((loop.time() - started) * 1000, 2)
            if attempt_started is not None:
                last_attempt_ms = round((loop.time() - attempt_started) * 1000, 2)
                attempt_outcomes.append(
                    {
                        "attempt": attempts,
                        "provider_status": provider_status,
                        "status": status,
                        "duration_ms": last_attempt_ms,
                    }
                )
            if error is not None:
                error.duration_ms = duration_ms
                error.last_attempt_ms = last_attempt_ms
            self._log_result(
                model if safe_model else None,
                status,
                provider_status,
                attempts,
                duration_ms,
                usage,
                phase if status in {"ai_timeout", "cancelled"} else None,
                error,
                attempt_outcomes,
            )

    @staticmethod
    def _log_result(
        model: str | None,
        status: str,
        provider_status: int | None,
        attempts: int,
        duration_ms: float,
        usage: TokenUsage | None,
        timeout_stage: str | None,
        error: AIProviderError | None,
        attempt_outcomes: list[dict[str, object]],
    ) -> None:
        event: dict[str, object] = {
            "event": "ai_generation",
            "request_id": current_request_id.get(),
            "provider": "gemini",
            "model": model,
            "status": status,
            "provider_status": provider_status,
            "attempts": attempts,
            "attempt_outcomes": attempt_outcomes,
            "duration_ms": duration_ms,
        }
        if timeout_stage is not None:
            event["stage"] = timeout_stage
        if error is not None:
            event.update(error.diagnostic_context())
        if usage is not None:
            event["usage"] = {
                key: value for key, value in asdict(usage).items() if value is not None
            }
        logger.info(json.dumps(event))
