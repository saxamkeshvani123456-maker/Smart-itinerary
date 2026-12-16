import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from enum import Enum

from google.genai.errors import APIError

from app.ai.output_diagnostics import OutputDiagnostics
from app.ai.provider import TokenUsage


class Failure(Enum):
    NOT_CONFIGURED = ("ai_not_configured", 503, "AI generation is not configured.")
    AUTHENTICATION = ("ai_authentication_failed", 503, "AI provider authentication failed.")
    MODEL = ("ai_model_unavailable", 503, "The configured AI model is unavailable.")
    RATE_LIMIT = ("ai_rate_limited", 503, "The AI provider rate limit was reached.")
    UNAVAILABLE = ("ai_unavailable", 503, "The AI provider is temporarily unavailable.")
    TIMEOUT = ("ai_timeout", 504, "The AI provider request timed out.")
    REJECTED = ("ai_request_rejected", 502, "The AI provider rejected the generation request.")
    EMPTY = ("ai_empty_output", 502, "The AI provider returned no structured output.")
    TRUNCATED = ("ai_truncated_output", 502, "The AI provider output was truncated.")
    BLOCKED = ("ai_blocked_output", 422, "The AI provider blocked the request or response.")
    INVALID = ("ai_invalid_output", 502, "The AI provider returned invalid structured output.")


class AIProviderError(Exception):
    def __init__(
        self,
        failure: Failure,
        *,
        retryable: bool = False,
        upstream_status: int | None = None,
        retry_after: float | None = None,
        diagnostics: OutputDiagnostics | None = None,
        failure_kind: str | None = None,
    ) -> None:
        self.code, self.http_status, message = failure.value
        self.retryable = retryable
        self.upstream_status = upstream_status
        self.retry_after = retry_after
        self.diagnostics = diagnostics
        self.timeout_stage: str | None = None
        self.failure_kind = failure_kind
        self.retry_skipped: str | None = None
        self.duration_ms: float | None = None
        self.last_attempt_ms: float | None = None
        self.attempts = 0
        self.model: str | None = None
        self.usage: TokenUsage | None = None
        super().__init__(message)

    def diagnostic_context(self) -> dict[str, object]:
        return {
            key: value
            for key, value in {
                "failure_kind": self.failure_kind,
                "upstream_status": self.upstream_status,
                "stage": self.timeout_stage,
                "retry_after_seconds": self.retry_after,
                "retry_skipped": self.retry_skipped,
                "last_attempt_ms": self.last_attempt_ms,
            }.items()
            if value is not None
        }


def _retry_after_header(value: str | None) -> float | None:
    if value is None:
        return None
    value = value.strip()
    if re.fullmatch(r"[0-9]{1,12}(\.[0-9]{1,9})?", value):
        return float(value)
    try:
        date = parsedate_to_datetime(value)
        return max(0.0, (date - datetime.now(UTC)).total_seconds()) if date.tzinfo else None
    except (ValueError, OverflowError):
        return None


def translate_gemini_error(exc: APIError) -> AIProviderError:
    payload = exc.details if isinstance(exc.details, dict) else {}
    error = payload.get("error", payload)
    details = error.get("details", []) if isinstance(error, dict) else []
    auth_error = False
    quota_error = False
    retry_hint = None
    for detail in details if isinstance(details, list) else []:
        if not isinstance(detail, dict):
            continue
        auth_error |= detail.get("reason") in (
            "API_KEY_INVALID",
            "API_KEY_EXPIRED",
            "API_KEY_SERVICE_BLOCKED",
            "API_KEY_HTTP_REFERRER_BLOCKED",
            "API_KEY_IP_ADDRESS_BLOCKED",
        )
        quota_error |= detail.get("@type") == "type.googleapis.com/google.rpc.QuotaFailure"
        delay = detail.get("retryDelay")
        if (
            detail.get("@type") == "type.googleapis.com/google.rpc.RetryInfo"
            and isinstance(delay, str)
            and re.fullmatch(r"[0-9]{1,12}(\.[0-9]{1,9})?s", delay)
        ):
            retry_hint = max(retry_hint or 0, float(delay[:-1]))

    code = exc.code
    if auth_error or code in {401, 403} or exc.status == "UNAUTHENTICATED":
        failure = Failure.AUTHENTICATION
    elif code == 404:
        failure = Failure.MODEL
    elif code == 429:
        failure = Failure.RATE_LIMIT
    elif code in {408, 504}:
        failure = Failure.TIMEOUT
    elif code in {500, 502, 503}:
        failure = Failure.UNAVAILABLE
    else:
        failure = Failure.REJECTED
    retryable = failure in {Failure.RATE_LIMIT, Failure.TIMEOUT, Failure.UNAVAILABLE}
    if retryable and exc.response is not None:
        header_timeout = _retry_after_header(exc.response.headers.get("Retry-After"))
        if header_timeout is not None:
            retry_hint = max(retry_hint or 0, header_timeout)
    return AIProviderError(
        failure,
        retryable=retryable,
        upstream_status=code,
        retry_after=retry_hint,
        failure_kind="upstream_quota" if code == 429 and quota_error else "upstream_http",
    )
