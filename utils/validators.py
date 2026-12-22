"""Strict request payload and query parameter validation helpers."""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from typing import Any

from flask import request

from utils.exceptions import ValidationError

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{2,32}$")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,64}$")


def get_json_body(required: bool = True) -> dict[str, Any]:
    data = request.get_json(silent=True)
    if data is None:
        if required:
            raise ValidationError("Request body must be valid JSON.")
        return {}
    if not isinstance(data, dict):
        raise ValidationError("JSON request body must be an object.")
    return data


def parse_pagination(default_per_page: int = 20, max_per_page: int = 100) -> tuple[int, int]:
    page = parse_int(request.args.get("page", 1), "page", min_val=1, default=1)
    per_page = parse_int(
        request.args.get("per_page", default_per_page),
        "per_page",
        min_val=1,
        max_val=max_per_page,
        default=default_per_page,
    )
    return page, per_page


def require_fields(data: dict[str, Any], fields: list[str] | tuple[str, ...]) -> None:
    missing = [f for f in fields if f not in data or data[f] is None or data[f] == ""]
    if missing:
        raise ValidationError(
            f"Missing required field(s): {', '.join(missing)}",
            details={"missing_fields": missing},
        )


def parse_string(
    value: Any,
    field: str,
    min_len: int = 1,
    max_len: int = 255,
    allow_none: bool = False,
) -> str | None:
    if value is None:
        if allow_none:
            return None
        raise ValidationError(f"{field} is required.", details={"field": field})
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a string.", details={"field": field})
    cleaned = value.strip()
    if len(cleaned) < min_len:
        raise ValidationError(f"{field} must be at least {min_len} character(s).", details={"field": field})
    if len(cleaned) > max_len:
        raise ValidationError(f"{field} must be at most {max_len} character(s).", details={"field": field})
    return cleaned


def parse_int(
    value: Any,
    field: str,
    min_val: int | None = None,
    max_val: int | None = None,
    default: int | None = None,
    allow_none: bool = False,
) -> int | None:
    if value is None or value == "":
        if allow_none:
            return None
        if default is not None:
            return default
        raise ValidationError(f"{field} is required.", details={"field": field})
    if isinstance(value, bool):
        raise ValidationError(f"{field} must be an integer.", details={"field": field})
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{field} must be an integer.", details={"field": field}) from exc
    if min_val is not None and parsed < min_val:
        raise ValidationError(f"{field} must be >= {min_val}.", details={"field": field})
    if max_val is not None and parsed > max_val:
        raise ValidationError(f"{field} must be <= {max_val}.", details={"field": field})
    return parsed


def parse_float(
    value: Any,
    field: str,
    min_val: float | None = None,
    max_val: float | None = None,
    default: float | None = None,
    allow_none: bool = False,
) -> float | None:
    if value is None or value == "":
        if allow_none:
            return None
        if default is not None:
            return default
        raise ValidationError(f"{field} is required.", details={"field": field})
    if isinstance(value, bool):
        raise ValidationError(f"{field} must be a number.", details={"field": field})
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{field} must be a number.", details={"field": field}) from exc
    if parsed != parsed or parsed in (float("inf"), float("-inf")):
        raise ValidationError(f"{field} must be a finite number.", details={"field": field})
    if min_val is not None and parsed < min_val:
        raise ValidationError(f"{field} must be >= {min_val}.", details={"field": field})
    if max_val is not None and parsed > max_val:
        raise ValidationError(f"{field} must be <= {max_val}.", details={"field": field})
    return parsed


def parse_bool(value: Any, field: str, default: bool | None = None) -> bool:
    if value is None or value == "":
        if default is not None:
            return default
        raise ValidationError(f"{field} is required.", details={"field": field})
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        norm = value.strip().lower()
        if norm in {"1", "true", "yes", "on"}:
            return True
        if norm in {"0", "false", "no", "off"}:
            return False
    raise ValidationError(f"{field} must be a boolean.", details={"field": field})


def parse_enum(
    value: Any,
    field: str,
    allowed: set[str] | frozenset[str],
    default: str | None = None,
    allow_none: bool = False,
) -> str | None:
    if value is None or value == "":
        if allow_none:
            return None
        if default is not None:
            return default
        raise ValidationError(f"{field} is required.", details={"field": field})
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a string.", details={"field": field})
    norm = value.strip().lower()
    if norm not in allowed:
        raise ValidationError(
            f"{field} must be one of: {', '.join(sorted(allowed))}.",
            details={"field": field, "allowed": sorted(allowed)},
        )
    return norm


def parse_datetime(
    value: Any,
    field: str,
    default_now: bool = False,
    allow_none: bool = False,
) -> datetime | None:
    if value is None or value == "":
        if default_now:
            return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
        if allow_none:
            return None
        raise ValidationError(f"{field} is required.", details={"field": field})
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        raw = value.strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError as exc:
            raise ValidationError(
                f"{field} must be an ISO-8601 datetime string.",
                details={"field": field},
            ) from exc
    else:
        raise ValidationError(f"{field} must be an ISO-8601 datetime string.", details={"field": field})
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt.replace(microsecond=0)


def parse_date(value: Any, field: str, allow_none: bool = False) -> date | None:
    if value is None or value == "":
        if allow_none:
            return None
        raise ValidationError(f"{field} is required.", details={"field": field})
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError as exc:
            raise ValidationError(f"{field} must be YYYY-MM-DD.", details={"field": field}) from exc
    raise ValidationError(f"{field} must be YYYY-MM-DD.", details={"field": field})


def parse_email(value: Any, field: str = "email") -> str:
    email = parse_string(value, field, min_len=5, max_len=255)
    assert email is not None
    if not EMAIL_RE.match(email):
        raise ValidationError(f"{field} must be a valid email address.", details={"field": field})
    return email.lower()


def parse_code(value: Any, field: str = "code") -> str:
    code = parse_string(value, field, min_len=2, max_len=32)
    assert code is not None
    if not CODE_RE.match(code):
        raise ValidationError(
            f"{field} may only contain letters, numbers, underscores, and hyphens (2-32 chars).",
            details={"field": field},
        )
    return code.upper()


def parse_username(value: Any, field: str = "username") -> str:
    username = parse_string(value, field, min_len=3, max_len=64)
    assert username is not None
    if not USERNAME_RE.match(username):
        raise ValidationError(
            f"{field} may only contain letters, numbers, dots, underscores, and hyphens (3-64 chars).",
            details={"field": field},
        )
    return username


def validate_config_value(raw_value: Any, value_type: str) -> str:
    """Validate and normalize a system_config value according to its declared value_type."""
    if value_type == "int":
        return str(parse_int(raw_value, "config_value"))
    if value_type == "float":
        return str(parse_float(raw_value, "config_value"))
    if value_type == "bool":
        return "true" if parse_bool(raw_value, "config_value") else "false"
    if value_type == "json":
        if isinstance(raw_value, (dict, list)):
            return json.dumps(raw_value)
        if isinstance(raw_value, str):
            try:
                return json.dumps(json.loads(raw_value))
            except ValueError as exc:
                raise ValidationError("config_value must be valid JSON.", details={"field": "config_value"}) from exc
        raise ValidationError("config_value must be valid JSON.", details={"field": "config_value"})
    text = parse_string(str(raw_value), "config_value", min_len=0, max_len=4000)
    return text or ""
