"""Authentication token/session helpers, RBAC decorators, and HTTP security headers."""

from __future__ import annotations

from functools import wraps
from typing import Any, Callable
from urllib.parse import urlparse

from flask import Flask, current_app, flash, g, redirect, request, session, url_for
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from utils.exceptions import ForbiddenError, UnauthorizedError

TOKEN_SALT = "urban-flood-auth-v1"


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=TOKEN_SALT)


def generate_auth_token(user: dict[str, Any]) -> str:
    payload = {
        "user_id": int(user["id"]),
        "username": user["username"],
        "role": user["role"],
    }
    return _serializer().dumps(payload)


def verify_auth_token(token: str) -> dict[str, Any]:
    max_age = int(current_app.config.get("TOKEN_MAX_AGE_SECONDS", 28800))
    try:
        data = _serializer().loads(token, max_age=max_age)
    except SignatureExpired as exc:
        raise UnauthorizedError("Authentication token has expired.") from exc
    except BadSignature as exc:
        raise UnauthorizedError("Invalid authentication token.") from exc
    if not isinstance(data, dict) or "user_id" not in data or "role" not in data:
        raise UnauthorizedError("Malformed authentication token payload.")
    return data


def get_current_user() -> dict[str, Any] | None:
    if hasattr(g, "current_user"):
        return g.current_user

    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if not token:
            raise UnauthorizedError("Bearer token is empty.")
        g.current_user = verify_auth_token(token)
        return g.current_user

    user_id = session.get("user_id")
    if user_id:
        g.current_user = {
            "user_id": int(user_id),
            "username": session.get("username", ""),
            "role": session.get("role", "viewer"),
        }
        return g.current_user

    g.current_user = None
    return None


def get_current_user_id() -> int | None:
    user = get_current_user()
    return int(user["user_id"]) if user else None


def get_request_meta() -> dict[str, str | None]:
    return {
        "ip_address": (request.remote_addr or "")[:45] or None,
        "user_agent": (request.headers.get("User-Agent") or "")[:255] or None,
    }


def login_required(fn: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any):
        user = get_current_user()
        if not user:
            raise UnauthorizedError("Authentication required.")
        return fn(*args, **kwargs)

    return wrapper


def read_auth_optional(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Allow public telemetry reads by default; enforce login if REQUIRE_AUTH_FOR_READS=true."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any):
        if current_app.config.get("REQUIRE_AUTH_FOR_READS", False):
            user = get_current_user()
            if not user:
                raise UnauthorizedError("Authentication required.")
        return fn(*args, **kwargs)

    return wrapper


def roles_required(*allowed_roles: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    allowed = {r.lower() for r in allowed_roles}

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any):
            user = get_current_user()
            if not user:
                raise UnauthorizedError("Authentication required.")
            if str(user.get("role", "")).lower() not in allowed:
                raise ForbiddenError(
                    "Insufficient permissions for this action.",
                    details={"required_roles": sorted(allowed)},
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def is_safe_next_url(target: str | None) -> bool:
    """Allow only local relative redirect targets to prevent open redirects."""
    if not target or not isinstance(target, str):
        return False
    if not target.startswith("/") or target.startswith("//") or "\\" in target:
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc


def safe_redirect_target(target: str | None, fallback_endpoint: str = "web.dashboard") -> str:
    if is_safe_next_url(target):
        return str(target)
    return url_for(fallback_endpoint)


def web_login_required(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Redirect unauthenticated browser requests to /login with a safe next parameter."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any):
        user = get_current_user()
        if not user:
            flash("Please sign in to access that workspace.", "warning")
            next_target = request.full_path.rstrip("?")
            if is_safe_next_url(next_target):
                return redirect(url_for("web.login", next=next_target))
            return redirect(url_for("web.login"))
        return fn(*args, **kwargs)

    return wrapper


def web_roles_required(*allowed_roles: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Enforce RBAC for browser HTML pages, rendering 403 when role is insufficient."""
    allowed = {r.lower() for r in allowed_roles}

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any):
            user = get_current_user()
            if not user:
                flash("Please sign in with an authorized account.", "warning")
                return redirect(url_for("web.login", next=request.path))
            if str(user.get("role", "")).lower() not in allowed:
                raise ForbiddenError(
                    "You do not have permission to access this administrative section.",
                    details={"required_roles": sorted(allowed)},
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def register_security_headers(app: Flask) -> None:
    @app.after_request
    def apply_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response
