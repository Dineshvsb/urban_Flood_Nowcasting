"""Phase 4 dashboard endpoints: GET /api/dashboard, GET /api/chart-data, and CSV export."""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, Response, request

from database.connection import get_db
from services.dashboard_service import DashboardService
from utils.responses import success_response
from utils.security import get_current_user, read_auth_optional
from utils.validators import parse_datetime, parse_int

dashboard_api_bp = Blueprint("dashboard_api", __name__, url_prefix="/api")


def _parse_dashboard_filters():
    location_id = parse_int(request.args.get("location_id"), "location_id", min_val=1, allow_none=True)
    hours = parse_int(request.args.get("hours", 24), "hours", min_val=1, max_val=720, default=24) or 24
    start = parse_datetime(request.args.get("start"), "start", allow_none=True)
    end = parse_datetime(request.args.get("end"), "end", allow_none=True)
    return location_id, hours, start, end


@dashboard_api_bp.route("/dashboard", methods=["GET"])
@read_auth_optional
def api_dashboard():
    location_id, hours, start, end = _parse_dashboard_filters()
    user = get_current_user()
    data = DashboardService(get_db()).get_interactive_dashboard(
        hours=hours,
        location_id=location_id,
        start=start,
        end=end,
        include_usernames=user is not None,
    )
    return success_response(data=data, message="Dashboard telemetry loaded.")


@dashboard_api_bp.route("/chart-data", methods=["GET"])
@read_auth_optional
def api_chart_data():
    location_id, hours, start, end = _parse_dashboard_filters()
    data = DashboardService(get_db()).get_chart_data(
        hours=hours,
        location_id=location_id,
        start=start,
        end=end,
    )
    return success_response(data=data, message="Chart datasets loaded.")


@dashboard_api_bp.route("/dashboard/export", methods=["GET"])
@read_auth_optional
def api_dashboard_export():
    location_id, hours, start, end = _parse_dashboard_filters()
    csv_text = DashboardService(get_db()).export_dashboard_csv(
        hours=hours,
        location_id=location_id,
        start=start,
        end=end,
    )
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"urban_flood_dashboard_{stamp}.csv"
    return Response(
        csv_text,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
