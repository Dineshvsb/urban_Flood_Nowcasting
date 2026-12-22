"""Alerts and Notification Centre API blueprint."""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, Response, request

from database.connection import get_db
from services.alert_service import AlertService
from utils.responses import paginated_response, success_response
from utils.security import (
    get_current_user_id,
    get_request_meta,
    login_required,
    read_auth_optional,
    roles_required,
)
from utils.validators import (
    get_json_body,
    parse_enum,
    parse_int,
    parse_pagination,
    parse_string,
    require_fields,
)

alerts_bp = Blueprint("alerts", __name__, url_prefix="/api/v1/alerts")
ALERT_SEVERITIES = frozenset({"advisory", "watch", "warning", "emergency"})
ALERT_STATUSES = frozenset({"active", "acknowledged", "resolved", "dismissed", "unresolved"})
ALERT_TYPES = frozenset(
    {
        "high_flood_probability",
        "medium_flood_risk",
        "drainage_blockage",
        "critical_water_level",
        "abnormal_drainage_flow",
    }
)
ALERT_CHANNELS = frozenset({"dashboard", "email", "sms", "webhook"})
ALERT_SORT_FIELDS = frozenset({"triggered_at", "severity", "status", "alert_type", "location_code"})
SORT_DIRS = frozenset({"asc", "desc"})


@alerts_bp.route("", methods=["GET"])
@read_auth_optional
def list_alerts():
    page, per_page = parse_pagination()
    status = parse_enum(request.args.get("status"), "status", ALERT_STATUSES, allow_none=True)
    severity = parse_enum(request.args.get("severity"), "severity", ALERT_SEVERITIES, allow_none=True)
    alert_type = parse_enum(request.args.get("alert_type"), "alert_type", ALERT_TYPES, allow_none=True)
    location_id = parse_int(request.args.get("location_id"), "location_id", min_val=1, allow_none=True)
    search = parse_string(request.args.get("q"), "q", min_len=1, max_len=120, allow_none=True)
    sort_by = parse_enum(request.args.get("sort_by"), "sort_by", ALERT_SORT_FIELDS, default="triggered_at") or "triggered_at"
    sort_dir = parse_enum(request.args.get("sort_dir"), "sort_dir", SORT_DIRS, default="desc") or "desc"
    items, total = AlertService(get_db()).list_alerts(
        page,
        per_page,
        status=status,
        severity=severity,
        alert_type=alert_type,
        location_id=location_id,
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return paginated_response(items, total, page, per_page, message="Flood alerts loaded.")


@alerts_bp.route("/active", methods=["GET"])
@read_auth_optional
def list_active_alerts():
    return success_response(
        data=AlertService(get_db()).list_active(),
        message="Active flood alerts loaded.",
    )


@alerts_bp.route("/export", methods=["GET"])
@read_auth_optional
def export_alerts():
    status = parse_enum(request.args.get("status"), "status", ALERT_STATUSES, allow_none=True)
    severity = parse_enum(request.args.get("severity"), "severity", ALERT_SEVERITIES, allow_none=True)
    alert_type = parse_enum(request.args.get("alert_type"), "alert_type", ALERT_TYPES, allow_none=True)
    location_id = parse_int(request.args.get("location_id"), "location_id", min_val=1, allow_none=True)
    search = parse_string(request.args.get("q"), "q", min_len=1, max_len=120, allow_none=True)
    csv_text = AlertService(get_db()).export_csv(status, severity, alert_type, location_id, search)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return Response(
        csv_text,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="flood_alerts_history_{stamp}.csv"'},
    )


@alerts_bp.route("/evaluate", methods=["POST"])
@roles_required("admin", "operator")
def evaluate_alerts():
    body = get_json_body(required=False)
    location_id = parse_int(body.get("location_id"), "location_id", min_val=1, allow_none=True)
    result = AlertService(get_db()).evaluate_all_conditions(
        actor_id=get_current_user_id(),
        req_meta=get_request_meta(),
        location_id=location_id,
    )
    return success_response(data=result, message="Condition evaluation completed.")


# --- Notification Centre ---
@alerts_bp.route("/notifications", methods=["GET"])
@read_auth_optional
def list_notifications():
    limit = parse_int(request.args.get("limit", 20), "limit", min_val=1, max_val=100, default=20) or 20
    return success_response(
        data=AlertService(get_db()).get_notifications_feed(limit=limit),
        message="Notifications loaded.",
    )


@alerts_bp.route("/notifications/<int:notification_id>/read", methods=["PATCH"])
@login_required
def mark_notification_read(notification_id: int):
    return success_response(
        data=AlertService(get_db()).mark_notification_read(notification_id),
        message="Notification marked as read.",
    )


@alerts_bp.route("/notifications/read-all", methods=["PATCH"])
@login_required
def mark_all_notifications_read():
    return success_response(
        data=AlertService(get_db()).mark_all_notifications_read(),
        message="All notifications marked as read.",
    )


@alerts_bp.route("/<int:alert_id>", methods=["GET"])
@read_auth_optional
def get_alert(alert_id: int):
    return success_response(
        data=AlertService(get_db()).get_alert_detail(alert_id),
        message="Flood alert detail loaded.",
    )


@alerts_bp.route("", methods=["POST"])
@roles_required("admin", "operator")
def create_alert():
    body = get_json_body()
    require_fields(body, ("location_id", "severity", "title", "message"))
    payload = {
        "location_id": parse_int(body.get("location_id"), "location_id", min_val=1),
        "prediction_id": parse_int(body.get("prediction_id"), "prediction_id", min_val=1, allow_none=True),
        "alert_type": parse_enum(body.get("alert_type"), "alert_type", ALERT_TYPES, default="high_flood_probability"),
        "severity": parse_enum(body.get("severity"), "severity", ALERT_SEVERITIES),
        "title": parse_string(body.get("title"), "title", min_len=3, max_len=160),
        "message": parse_string(body.get("message"), "message", min_len=3, max_len=2000),
        "trigger_reason": parse_string(body.get("trigger_reason"), "trigger_reason", min_len=1, max_len=500, allow_none=True),
        "channel": parse_enum(body.get("channel"), "channel", ALERT_CHANNELS, default="dashboard"),
    }
    created = AlertService(get_db()).create_alert(payload, get_current_user_id(), get_request_meta())
    return success_response(data=created, message="Flood alert created.", status_code=201)


@alerts_bp.route("/<int:alert_id>/acknowledge", methods=["PATCH"])
@roles_required("admin", "operator")
def acknowledge_alert(alert_id: int):
    actor_id = get_current_user_id()
    assert actor_id is not None
    updated = AlertService(get_db()).acknowledge_alert(alert_id, actor_id, get_request_meta())
    return success_response(data=updated, message="Alert acknowledged.")


@alerts_bp.route("/<int:alert_id>/resolve", methods=["PATCH"])
@roles_required("admin", "operator")
def resolve_alert(alert_id: int):
    body = get_json_body(required=False)
    note = parse_string(body.get("resolution_note"), "resolution_note", min_len=1, max_len=2000, allow_none=True)
    actor_id = get_current_user_id()
    assert actor_id is not None
    updated = AlertService(get_db()).resolve_alert(alert_id, actor_id, note, get_request_meta())
    return success_response(data=updated, message="Alert resolved.")


@alerts_bp.route("/<int:alert_id>/dismiss", methods=["PATCH"])
@roles_required("admin")
def dismiss_alert(alert_id: int):
    body = get_json_body(required=False)
    note = parse_string(body.get("resolution_note"), "resolution_note", min_len=1, max_len=2000, allow_none=True)
    actor_id = get_current_user_id()
    assert actor_id is not None
    updated = AlertService(get_db()).dismiss_alert(alert_id, actor_id, note, get_request_meta())
    return success_response(data=updated, message="Alert dismissed.")
