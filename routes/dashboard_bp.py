"""Dashboard API blueprint."""

from __future__ import annotations

from flask import Blueprint, request

from database.connection import get_db
from services.dashboard_service import DashboardService
from utils.responses import success_response
from utils.security import read_auth_optional
from utils.validators import parse_int

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/api/v1/dashboard")


@dashboard_bp.route("/summary", methods=["GET"])
@read_auth_optional
def dashboard_summary():
    service = DashboardService(get_db())
    return success_response(data=service.get_summary(), message="Dashboard summary loaded.")


@dashboard_bp.route("/map", methods=["GET"])
@read_auth_optional
def dashboard_map():
    risk = (request.args.get("risk") or "").strip().lower() or None
    search = (request.args.get("q") or "").strip() or None
    if risk and risk not in {"low", "medium", "high", "none"}:
        risk = None
    service = DashboardService(get_db())
    return success_response(
        data=service.get_map_snapshot(risk_filter=risk, search=search),
        message="Dashboard map snapshot loaded.",
    )


@dashboard_bp.route("/trends", methods=["GET"])
@read_auth_optional
def dashboard_trends():
    hours = parse_int(request.args.get("hours", 24), "hours", min_val=1, max_val=168, default=24)
    location_id = parse_int(request.args.get("location_id"), "location_id", min_val=1, allow_none=True)
    service = DashboardService(get_db())
    return success_response(
        data=service.get_trends(hours=hours or 24, location_id=location_id),
        message="Dashboard trends loaded.",
    )
