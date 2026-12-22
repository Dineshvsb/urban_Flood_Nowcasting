"""Native session-backed CSRF protection (no external flask-wtf dependency required)."""

from __future__ import annotations

import hmac
import secrets
from typing import Final

from flask import Flask, current_app, request, session

from utils.exceptions import ForbiddenError

CSRF_SESSION_KEY: Final[str] = "_csrf_token"
CSRF_HEADER_NAME: Final[str] = "X-CSRF-Token"
CSRF_FORM_FIELD: Final[str] = "csrf_token"
SAFE_METHODS: Final[frozenset[str]] = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})
HTML_FORM_TYPES: Final[frozenset[str]] = frozenset(
    {"application/x-www-form-urlencoded", "multipart/form-data", "text/plain"}
)


def get_csrf_token() -> str:
    """Return the active session's CSRF token, generating one on first access."""
    token = session.get(CSRF_SESSION_KEY)
    if not token or not isinstance(token, str):
        token = secrets.token_urlsafe(32)
        session[CSRF_SESSION_KEY] = token
    return token


def rotate_csrf_token() -> str:
    """Issue a fresh CSRF token after login/privilege changes."""
    token = secrets.token_urlsafe(32)
    session[CSRF_SESSION_KEY] = token
    return token


def _extract_submitted_token() -> str:
    header_tok = request.headers.get(CSRF_HEADER_NAME)
    if header_tok:
        return header_tok.strip()
    form_tok = request.form.get(CSRF_FORM_FIELD)
    if form_tok:
        return form_tok.strip()
    if request.is_json:
        body = request.get_json(silent=True)
        if isinstance(body, dict) and isinstance(body.get(CSRF_FORM_FIELD), str):
            return body[CSRF_FORM_FIELD].strip()
    return ""


def _requires_csrf_check() -> bool:
    if not current_app.config.get("CSRF_ENABLED", True):
        return False
    if request.method in SAFE_METHODS:
        return False
    # Stateless Bearer-token API clients are not exposed to ambient cookie CSRF.
    if request.headers.get("Authorization", "").lower().startswith("bearer "):
        return False
    # Non-API web routes always enforce CSRF for state-changing requests.
    if not request.path.startswith("/api/"):
        return True
    # API calls authenticated via session cookie (or submitted as browser forms) require CSRF.
    if session.get("user_id") is not None:
        return True
    if (request.mimetype or "").lower() in HTML_FORM_TYPES:
        return True
    return False


def register_csrf_protection(app: Flask) -> None:
    """Register Jinja token helper and automatic request CSRF verification."""
    app.jinja_env.globals["csrf_token"] = get_csrf_token

    @app.before_request
    def _verify_csrf() -> None:
        if not _requires_csrf_check():
            return
        expected = session.get(CSRF_SESSION_KEY)
        submitted = _extract_submitted_token()
        if not expected or not submitted or not hmac.compare_digest(str(expected), str(submitted)):
            raise ForbiddenError(
                "Invalid or missing CSRF token. Please refresh the page and try again.",
                error_code="CSRF_INVALID",
            )
