"""Health and readiness endpoint blueprint."""

from __future__ import annotations

from flask import Blueprint, current_app

from database.connection import get_db
from utils.responses import success_response

health_bp = Blueprint("health", __name__, url_prefix="/api/v1/health")


@health_bp.route("", methods=["GET"])
def health_check():
    db_status = get_db().ping()
    http_status = 200 if db_status.get("connected") else 503
    return success_response(
        data={
            "status": "ok" if db_status.get("connected") else "degraded",
            "service": "urban-flood-nowcasting-api",
            "environment": current_app.config.get("ENV_NAME", "unknown"),
            "database": db_status,
        },
        message="Service healthy." if http_status == 200 else "Database unreachable.",
        status_code=http_status,
    )
