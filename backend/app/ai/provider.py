from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel


@dataclass(frozen=True, slots=True)
class TokenUsage:
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None


@dataclass(frozen=True, slots=True)
class GenerationOptions:
    max_output_tokens: int
    attempt_timeout_seconds: float
    overall_timeout_seconds: float
    max_retries: int
    prepare_output: Callable[[object], object] | None = None
    capture_response: Callable[[str], None] | None = None


@dataclass(frozen=True, slots=True)
class GenerationResult[T: BaseModel]:
    output: T
    model: str
    usage: TokenUsage | None
    attempts: int
    duration_ms: float


class AIProvider(Protocol):
    async def generate_structured[T: BaseModel](
        self,
        *,
        system_instruction: str,
        user_input: str | BaseModel,
        response_schema: type[T],
        options: GenerationOptions | None = None,
    ) -> GenerationResult[T]: ...
