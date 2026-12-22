"""Typed application exceptions and centralized Flask error handlers."""

from __future__ import annotations

import logging
from typing import Any

from flask import Flask
from werkzeug.exceptions import HTTPException

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Base structured exception mapped deterministically to JSON API responses."""

    status_code: int = 500
    error_code: str = "INTERNAL_ERROR"

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        error_code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code
        if error_code is not None:
            self.error_code = error_code
        self.details = details or {}


class ValidationError(AppError):
    status_code = 400
    error_code = "VALIDATION_ERROR"


class UnauthorizedError(AppError):
    status_code = 401
    error_code = "UNAUTHORIZED"


class ForbiddenError(AppError):
    status_code = 403
    error_code = "FORBIDDEN"


class NotFoundError(AppError):
    status_code = 404
    error_code = "NOT_FOUND"


class ConflictError(AppError):
    status_code = 409
    error_code = "CONFLICT"


class DatabaseError(AppError):
    status_code = 503
    error_code = "DATABASE_ERROR"


def _wants_html() -> bool:
    from flask import request

    if request.path.startswith("/api/"):
        return False
    best = request.accept_mimetypes.best_match(["text/html", "application/json"])
    return best == "text/html"


def register_error_handlers(app: Flask) -> None:
    """Register global handlers returning JSON for /api/* and themed pages for browser routes."""
    from flask import render_template

    from utils.responses import error_response

    def _render_error_page(status_code: int, code: str, message: str):
        template_map = {403: "errors/403.html", 404: "errors/404.html"}
        tpl = template_map.get(status_code, "errors/500.html")
        return render_template(tpl, status_code=status_code, error_code=code, error_message=message), status_code

    @app.errorhandler(AppError)
    def handle_app_error(exc: AppError):
        if exc.status_code >= 500:
            logger.error("%s: %s (details=%s)", exc.error_code, exc.message, exc.details)
        if _wants_html():
            return _render_error_page(exc.status_code, exc.error_code, exc.message)
        return error_response(
            message=exc.message,
            code=exc.error_code,
            status_code=exc.status_code,
            details=exc.details or None,
        )

    @app.errorhandler(HTTPException)
    def handle_http_exception(exc: HTTPException):
        code_map = {
            400: "BAD_REQUEST",
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            413: "PAYLOAD_TOO_LARGE",
            415: "UNSUPPORTED_MEDIA_TYPE",
            429: "RATE_LIMITED",
        }
        status = exc.code or 500
        code = code_map.get(status, "HTTP_ERROR")
        message = exc.description or exc.name
        if _wants_html():
            return _render_error_page(status, code, message)
        return error_response(message=message, code=code, status_code=status)

    @app.errorhandler(Exception)
    def handle_unexpected_error(exc: Exception):
        logger.exception("Unhandled application error: %s", exc)
        if _wants_html():
            return _render_error_page(500, "INTERNAL_ERROR", "An unexpected internal error occurred.")
        return error_response(
            message="An unexpected internal error occurred.",
            code="INTERNAL_ERROR",
            status_code=500,
        )
