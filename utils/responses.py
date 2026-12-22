"""Consistent JSON API response builders and type-safe JSON serialization."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from flask import jsonify
from flask.json.provider import DefaultJSONProvider


def _utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


class FloodJSONProvider(DefaultJSONProvider):
    """Custom Flask JSON provider serializing Decimal and date/datetime cleanly."""

    @staticmethod
    def default(o: Any) -> Any:
        if isinstance(o, Decimal):
            return float(o)
        if isinstance(o, (datetime, date)):
            return o.isoformat()
        return DefaultJSONProvider.default(o)


def serialize_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: serialize_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [serialize_value(v) for v in value]
    return value


def success_response(
    data: Any = None,
    message: str = "OK",
    status_code: int = 200,
    meta: dict[str, Any] | None = None,
):
    payload_meta: dict[str, Any] = {"timestamp": _utc_timestamp()}
    if meta:
        payload_meta.update(meta)
    return (
        jsonify(
            {
                "success": True,
                "message": message,
                "data": data,
                "meta": payload_meta,
            }
        ),
        status_code,
    )


def paginated_response(
    items: list[dict[str, Any]],
    total: int,
    page: int,
    per_page: int,
    message: str = "OK",
    extra_meta: dict[str, Any] | None = None,
):
    total_pages = (total + per_page - 1) // per_page if per_page > 0 else 0
    meta: dict[str, Any] = {
        "pagination": {
            "page": page,
            "per_page": per_page,
            "total": total,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_prev": page > 1,
        }
    }
    if extra_meta:
        meta.update(extra_meta)
    return success_response(data=items, message=message, status_code=200, meta=meta)


def error_response(
    message: str,
    code: str = "ERROR",
    status_code: int = 400,
    details: dict[str, Any] | None = None,
):
    error_obj: dict[str, Any] = {"code": code, "message": message}
    if details:
        error_obj["details"] = details
    return (
        jsonify(
            {
                "success": False,
                "error": error_obj,
                "meta": {"timestamp": _utc_timestamp()},
            }
        ),
        status_code,
    )
