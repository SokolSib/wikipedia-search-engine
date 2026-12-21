"""One error format for every failure: ``{"error": {"code", "message", "details"?}}`` (go-0 design §2.4).

Domain errors -> HTTP status in this single place (analysis D-go3-6), the same role as the team's
``AddMoedeloApiResponseBehavior``. FastAPI's own validation and 404/405 answers are converted to the same format.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from wse_search_api.domain.errors import (
    EmbeddingBackendError,
    EmbeddingTimeoutError,
    EmbeddingUnavailableError,
    IndexUnavailableError,
    InvalidQueryError,
    ResultWindowExceededError,
    SearchBackendError,
    SearchError,
    SearchTimeoutError,
    SearchUnavailableError,
)

_log = logging.getLogger(__name__)

# Order matters only for subclasses; these are siblings under SearchError.
DOMAIN_ERRORS: dict[type[SearchError], tuple[int, str]] = {
    InvalidQueryError: (422, "validation_error"),
    ResultWindowExceededError: (400, "result_window_exceeded"),
    IndexUnavailableError: (503, "index_unavailable"),
    SearchUnavailableError: (503, "search_unavailable"),
    SearchTimeoutError: (504, "search_timeout"),
    SearchBackendError: (502, "search_backend_error"),
    EmbeddingUnavailableError: (503, "embedding_unavailable"),
    EmbeddingTimeoutError: (504, "embedding_timeout"),
    EmbeddingBackendError: (502, "embedding_error"),
}


def error_response(
    status: int,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    error: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return JSONResponse({"error": error}, status_code=status, headers=headers)


async def _on_search_error(request: Request, exc: Exception) -> JSONResponse:
    status, code = next(
        (mapped for kind, mapped in DOMAIN_ERRORS.items() if isinstance(exc, kind)), (500, "internal_error")
    )
    level = logging.WARNING if status >= 500 else logging.INFO  # noqa: PLR2004 - HTTP class boundary
    _log.log(level, "search rejected", extra={"status": status, "code": code, "reason": str(exc)})
    return error_response(status, code, str(exc))


async def _on_validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101 - registered for this type only
    details = [{"loc": ".".join(str(part) for part in error["loc"]), "msg": error["msg"]} for error in exc.errors()]
    _log.info("request rejected", extra={"status": 422, "code": "validation_error", "details": details})
    return error_response(422, "validation_error", "invalid request parameters", details)


async def _on_http_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)  # noqa: S101 - registered for this type only
    code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
    return error_response(exc.status_code, code, str(exc.detail), headers=exc.headers)  # 405 keeps Allow


async def _on_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    _log.exception("unexpected error", exc_info=exc)
    return error_response(500, "internal_error", "internal error")


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(SearchError, _on_search_error)
    app.add_exception_handler(RequestValidationError, _on_validation_error)
    app.add_exception_handler(StarletteHTTPException, _on_http_error)
    app.add_exception_handler(Exception, _on_unexpected_error)
