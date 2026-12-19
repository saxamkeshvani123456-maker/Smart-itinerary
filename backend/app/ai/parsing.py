import json
import re
from collections.abc import Callable
from typing import Any, get_args

from google.genai.types import BlockedReason, FinishReason, GenerateContentResponse
from pydantic import BaseModel, ValidationError
from pydantic_core.core_schema import ErrorType

from app.ai.errors import AIProviderError, Failure
from app.ai.output_diagnostics import CORRECTABLE_ERRORS, OutputDiagnostics, OutputIssue
from app.ai.provider import TokenUsage

FILTERED = {
    FinishReason.SAFETY,
    FinishReason.BLOCKLIST,
    FinishReason.PROHIBITED_CONTENT,
    FinishReason.SPII,
    FinishReason.RECITATION,
    FinishReason.IMAGE_SAFETY,
    FinishReason.IMAGE_PROHIBITED_CONTENT,
    FinishReason.IMAGE_RECITATION,
    FinishReason.ESCALATION,
    FinishReason.PUP_LIMITED_DISABLED,
}
JSON_FENCE = re.compile(r"\s*```(?:json)?[ \t]*\r?\n(.*?)\r?\n```\s*", re.DOTALL | re.IGNORECASE)
BUILTIN_ERROR_TYPES = frozenset(get_args(ErrorType))


def _safe_path(
    location: tuple[str | int, ...],
    wire_schema: dict[str, Any],
) -> list[str | int]:
    """Emit known schema properties and array positions, never arbitrary JSON keys."""
    nodes = [wire_schema]
    result: list[str | int] = []
    for part in location:
        pending = list(nodes)
        nodes = []
        seen: set[int] = set()
        while pending:
            node = pending.pop()
            if id(node) in seen:
                continue
            seen.add(id(node))
            ref = node.get("$ref", "")
            if ref.startswith("#/$defs/"):
                target = wire_schema.get("$defs", {}).get(ref.removeprefix("#/$defs/"))
                if isinstance(target, dict):
                    pending.append(target)
            else:
                pending.extend(node.get("anyOf", []))
                if isinstance(part, str) and part in node.get("properties", {}):
                    nodes.append(node["properties"][part])
                elif type(part) is int and node.get("type") == "array" and "items" in node:
                    nodes.append(node["items"])
        if not nodes:
            break
        result.append(part)
    return result


def _diagnose(error: ValidationError, text: str, schema: type[BaseModel]) -> OutputDiagnostics:
    count = error.error_count()
    entries = error.errors(include_url=False, include_input=False)
    if any(entry["type"] == "json_invalid" for entry in entries):
        try:
            json.loads(text)
        except json.JSONDecodeError as exc:
            return OutputDiagnostics(category="json_syntax", line=exc.lineno, column=exc.colno)
        except (RecursionError, ValueError):
            pass
        return OutputDiagnostics(category="json_syntax")
    wire_schema = schema.model_json_schema()
    issues = []
    for entry in entries[:12]:
        kind = entry["type"]
        if kind in CORRECTABLE_ERRORS:
            message = CORRECTABLE_ERRORS[kind]
        elif kind == "extra_forbidden":
            message = "Remove the unsupported field from the indicated object."
        elif kind == "itinerary_image_hint":
            message = "Use geographic search text without URLs, and only on attractions."
        else:
            # Error messages/context can contain model output, including custom validator values.
            kind = kind if kind in BUILTIN_ERROR_TYPES else "other_validation_error"
            message = "Check this value against the response schema."
        suffix = entry.get("ctx", {}).get("path")
        path = entry["loc"]
        if kind.startswith("itinerary_") and isinstance(suffix, list):
            path = (*path, *suffix)
        issues.append(
            OutputIssue(path=_safe_path(path, wire_schema), error_type=kind, message=message)
        )
    return OutputDiagnostics(category="schema_validation", issues=tuple(issues), issue_count=count)


def extract_usage(response: GenerateContentResponse) -> TokenUsage | None:
    metadata = response.usage_metadata
    if metadata is None:
        return None
    usage = TokenUsage(
        metadata.prompt_token_count, metadata.candidates_token_count, metadata.total_token_count
    )
    if usage.input_tokens is usage.output_tokens is usage.total_tokens is None:
        return None
    return usage


def validate_output_json[T: BaseModel](
    text: str,
    schema: type[T],
    prepare_output: Callable[[object], object] | None = None,
) -> T:
    if prepare_output is not None:
        try:
            payload = json.loads(text)
        except (ValueError, RecursionError):
            pass  # Let strict JSON validation produce the original sanitized diagnostics.
        else:
            prepared = prepare_output(payload)
            if prepared is not payload:
                text = json.dumps(prepared, separators=(",", ":"))
    try:
        return schema.model_validate_json(text, strict=True)
    except ValidationError as exc:
        raise AIProviderError(Failure.INVALID, diagnostics=_diagnose(exc, text, schema)) from None


def candidate_text(response: GenerateContentResponse) -> str:
    """Return the generated candidate text before JSON normalization."""
    if not response.candidates:
        return ""
    candidate = response.candidates[0]
    parts = candidate.content.parts if candidate.content else None
    return "".join(part.text or "" for part in parts or [] if not part.thought)


def parse_output[T: BaseModel](
    response: GenerateContentResponse,
    schema: type[T],
    prepare_output: Callable[[object], object] | None = None,
) -> T:
    feedback = response.prompt_feedback
    if feedback and feedback.block_reason not in (None, BlockedReason.BLOCKED_REASON_UNSPECIFIED):
        raise AIProviderError(Failure.BLOCKED)
    if not response.candidates:
        raise AIProviderError(Failure.EMPTY)
    candidate = response.candidates[0]
    if candidate.finish_reason in FILTERED or any(
        rating.blocked for rating in (candidate.safety_ratings or [])
    ):
        raise AIProviderError(Failure.BLOCKED)
    if candidate.finish_reason == FinishReason.MAX_TOKENS:
        raise AIProviderError(Failure.TRUNCATED)
    text = candidate_text(response)
    if not text.strip():
        raise AIProviderError(Failure.EMPTY)
    if candidate.finish_reason != FinishReason.STOP:
        raise AIProviderError(
            Failure.INVALID, diagnostics=OutputDiagnostics(category="candidate_finish")
        )
    if wrapper := JSON_FENCE.fullmatch(text):
        text = wrapper[1]
    return validate_output_json(text, schema, prepare_output)
