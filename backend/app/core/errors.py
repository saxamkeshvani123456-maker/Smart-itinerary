from http import HTTPStatus

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail
    request_id: str


def error_response(request: Request, status: int, code: str, message: str) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorDetail(code=code, message=message), request_id=request.state.request_id
    )
    return JSONResponse(status_code=status, content=body.model_dump())


def internal_error(request: Request, status: int = 500) -> JSONResponse:
    return error_response(request, status, "internal_server_error", "An unexpected error occurred.")


async def handle_http_error(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, HTTPException)
    response: Response
    if exc.status_code >= 500:
        response = internal_error(request, exc.status_code)
    elif exc.status_code in {204, 304} or exc.status_code < 200:
        response = Response(status_code=exc.status_code)
    else:
        try:
            message = HTTPStatus(exc.status_code).phrase
        except ValueError:
            message = "The request could not be completed."
        response = error_response(request, exc.status_code, f"http_{exc.status_code}", message)
    for name, value in (exc.headers or {}).items():
        if name.lower() not in {"content-length", "content-type", "x-request-id"}:
            response.headers[name] = value
    return response


async def handle_validation_error(request: Request, _exc: Exception) -> JSONResponse:
    return error_response(
        request, 422, "validation_error", "The request contains invalid or missing data."
    )
