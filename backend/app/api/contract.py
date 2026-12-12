"""Shared /api/v1 contract: error envelope, request IDs and pagination (issue #41).

See docs/architecture/contracts/api-conventions.md. Everything here is additive: error responses keep the
legacy ``detail`` field that existing clients read, and gain an ``error`` object with a stable code.
"""
import logging
import re
import uuid
from dataclasses import dataclass

from fastapi import FastAPI, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("trinetra.api")

REQUEST_ID_HEADER = "X-Request-ID"
TOTAL_COUNT_HEADER = "X-Total-Count"
MAX_PAGE_SIZE = 100
_REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,64}")

# Stable, documented error codes. Clients branch on these, never on message text.
ERROR_CODES = {
    400: "bad_request",
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    422: "validation_failed",
    429: "rate_limited",
    500: "internal_error",
    502: "upstream_failed",
    503: "unavailable",
}


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or uuid.uuid4().hex


def error_response(request: Request, status: int, detail, message: str | None = None, headers=None) -> JSONResponse:
    request_id = _request_id(request)
    code = ERROR_CODES.get(status, "http_error")
    if message is None:
        message = detail if isinstance(detail, str) else code.replace("_", " ").capitalize()
    body = {"detail": jsonable_encoder(detail), "error": {"code": code, "message": message, "request_id": request_id}}
    merged = {**(headers or {}), REQUEST_ID_HEADER: request_id}
    return JSONResponse(body, status_code=status, headers=merged)


async def _http_exception(request: Request, exc: StarletteHTTPException):
    return error_response(request, exc.status_code, exc.detail, headers=getattr(exc, "headers", None))


async def _validation_exception(request: Request, exc: RequestValidationError):
    return error_response(request, 422, exc.errors(), message="Request validation failed")


async def _unhandled_exception(request: Request, exc: Exception):
    logger.exception("unhandled error", extra={"request_id": _request_id(request)})
    return error_response(request, 500, "Internal server error")


def install_contract(app: FastAPI) -> None:
    """Attach request IDs and the error envelope to an application."""

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        incoming = request.headers.get(REQUEST_ID_HEADER, "")
        request.state.request_id = incoming if _REQUEST_ID_PATTERN.fullmatch(incoming) else uuid.uuid4().hex
        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request.state.request_id
        return response

    app.add_exception_handler(StarletteHTTPException, _http_exception)
    app.add_exception_handler(RequestValidationError, _validation_exception)
    app.add_exception_handler(Exception, _unhandled_exception)


@dataclass(frozen=True)
class Page:
    limit: int
    offset: int


def page_params(
    limit: int = Query(MAX_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE, description="Items per page (1-100)"),
    offset: int = Query(0, ge=0, description="Items to skip"),
) -> Page:
    return Page(limit=limit, offset=offset)


def set_total(response: Response, total: int) -> None:
    response.headers[TOTAL_COUNT_HEADER] = str(total)
