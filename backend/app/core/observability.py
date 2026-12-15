import json
import logging
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.errors import error_response, internal_error

logger = logging.getLogger("smart_itinerary.requests")
current_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


class RequestMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = uuid4().hex
        request.state.request_id = request_id
        started = perf_counter()
        exception_type = None
        token = current_request_id.set(request_id)

        try:
            response = await call_next(request)
        except Exception as exc:
            exception_type = type(exc).__name__
            response = internal_error(request)
        finally:
            current_request_id.reset(token)

        # The framework body limiter may reject a request before the route handler runs.
        if response.status_code == 413 and response.headers.get("content-type", "").startswith(
            "text/plain"
        ):
            response = error_response(request, 413, "http_413", "The request body is too large.")

        response.headers["X-Request-ID"] = request_id
        level = logging.ERROR if response.status_code >= 500 else logging.INFO
        route = getattr(request.scope.get("route"), "path", None)
        event = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": logging.getLevelName(level),
            "event": "http_request",
            "request_id": request_id,
            "method": request.method,
            "route": route,
            "status": response.status_code,
            "duration_ms": round((perf_counter() - started) * 1000, 2),
        }
        if exception_type is not None:
            event["exception_type"] = exception_type
        logger.log(level, json.dumps(event))
        return response
