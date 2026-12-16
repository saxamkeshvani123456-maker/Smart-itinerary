import asyncio
import json
import sys
from dataclasses import asdict
from enum import StrEnum
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, ValidationError

from app.ai.errors import AIProviderError
from app.ai.gemini import GeminiProvider
from app.core.config import Settings
from app.core.errors import ErrorDetail, ErrorResponse
from app.core.observability import current_request_id


class DiagnosticStatus(StrEnum):
    OK = "ok"


class DiagnosticOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: DiagnosticStatus


async def diagnose() -> int:
    request_id = uuid4().hex
    token = current_request_id.set(request_id)
    try:
        provider = GeminiProvider(Settings())
        try:
            result = await provider.generate_structured(
                system_instruction="Return the requested diagnostic status as JSON.",
                user_input="Report status ok.",
                response_schema=DiagnosticOutput,
            )
        finally:
            await provider.aclose()
    except AIProviderError as exc:
        body = ErrorResponse(
            error=ErrorDetail(code=exc.code, message=str(exc)), request_id=request_id
        )
        print(
            json.dumps(
                body.model_dump()
                | {
                    "attempts": exc.attempts,
                    "duration_ms": exc.duration_ms,
                    "model": exc.model,
                    **exc.diagnostic_context(),
                }
            ),
            file=sys.stderr,
        )
        return 1
    except ValidationError:
        body = ErrorResponse(
            error=ErrorDetail(
                code="ai_configuration_invalid", message="Gemini settings are invalid."
            ),
            request_id=request_id,
        )
        print(body.model_dump_json(), file=sys.stderr)
        return 1
    finally:
        current_request_id.reset(token)

    usage = asdict(result.usage) if result.usage is not None else {}
    print(
        json.dumps(
            {
                "request_id": request_id,
                "status": result.output.status.value,
                "model": result.model,
                "attempts": result.attempts,
                "duration_ms": result.duration_ms,
                "usage": {key: value for key, value in usage.items() if value is not None} or None,
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(diagnose()))
