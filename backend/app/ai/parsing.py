from google.genai.types import BlockedReason, FinishReason, GenerateContentResponse
from pydantic import BaseModel, ValidationError

from app.ai.errors import AIProviderError, Failure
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


def parse_output[T: BaseModel](response: GenerateContentResponse, schema: type[T]) -> T:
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
    parts = candidate.content.parts if candidate.content else None
    text = "".join(part.text or "" for part in parts or [] if not part.thought)
    if not text.strip():
        raise AIProviderError(Failure.EMPTY)
    if candidate.finish_reason != FinishReason.STOP:
        raise AIProviderError(Failure.INVALID)
    try:
        return schema.model_validate_json(text, strict=True)
    except ValidationError:
        raise AIProviderError(Failure.INVALID) from None
