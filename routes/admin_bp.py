"""Administration, reporting (CSV/PDF), database browser, and authentication API blueprint."""

from __future__ import annotations

from flask import Blueprint, Response, request, session

from database.connection import get_db
from services.admin_service import AdminService
from services.auth_service import AuthService
from utils.responses import paginated_response, success_response
from utils.security import get_current_user_id, get_request_meta, login_required, roles_required
from utils.validators import (
    get_json_body,
    parse_bool,
    parse_date,
    parse_datetime,
    parse_email,
    parse_enum,
    parse_float,
    parse_int,
    parse_pagination,
    parse_string,
    parse_username,
    require_fields,
)

admin_bp = Blueprint("admin", __name__, url_prefix="/api/v1/admin")
USER_ROLES = frozenset({"admin", "operator", "viewer"})
LOG_STATUSES = frozenset({"success", "failure"})
HISTORY_SEVERITIES = frozenset({"minor", "moderate", "severe", "catastrophic"})
REPORT_FORMATS = frozenset({"csv", "pdf"})


# --- Auth ---
@admin_bp.route("/auth/login", methods=["POST"])
def login():
    body = get_json_body()
    require_fields(body, ("identifier", "password"))
    identifier = parse_string(body.get("identifier"), "identifier", min_len=3, max_len=255)
    password = parse_string(body.get("password"), "password", min_len=1, max_len=255)
    assert identifier is not None and password is not None
    req_meta = get_request_meta()
    result = AuthService(get_db()).authenticate(
        identifier,
        password,
        ip_address=req_meta.get("ip_address"),
        user_agent=req_meta.get("user_agent"),
    )
    session["user_id"] = result["user"]["id"]
    session["username"] = result["user"]["username"]
    session["role"] = result["user"]["role"]
    return success_response(data=result, message="Authentication successful.")


@admin_bp.route("/auth/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    return success_response(data={"logged_out": True}, message="Logged out.")


@admin_bp.route("/auth/me", methods=["GET"])
@login_required
def auth_me():
    user_id = get_current_user_id()
    assert user_id is not None
    return success_response(data=AuthService(get_db()).get_profile(user_id), message="Profile loaded.")


# --- Dashboard Stats ---
@admin_bp.route("/stats", methods=["GET"])
@roles_required("admin")
def system_stats():
    return success_response(data=AdminService(get_db()).get_stats(), message="System statistics loaded.")


# --- Users ---
@admin_bp.route("/users", methods=["GET"])
@roles_required("admin")
def list_users():
    page, per_page = parse_pagination()
    role = parse_enum(request.args.get("role"), "role", USER_ROLES, allow_none=True)
    search = parse_string(request.args.get("q"), "q", min_len=1, max_len=120, allow_none=True)
    items, total = AdminService(get_db()).list_users(page, per_page, role=role, search=search)
    return paginated_response(items, total, page, per_page, message="Users loaded.")


@admin_bp.route("/users/<int:user_id>", methods=["GET"])
@roles_required("admin")
def get_user(user_id: int):
    return success_response(data=AdminService(get_db()).get_user(user_id), message="User detail loaded.")


@admin_bp.route("/users", methods=["POST"])
@roles_required("admin")
def create_user():
    body = get_json_body()
    require_fields(body, ("username", "email", "password", "full_name"))
    username = parse_username(body.get("username"))
    email = parse_email(body.get("email"))
    password = parse_string(body.get("password"), "password", min_len=8, max_len=255)
    full_name = parse_string(body.get("full_name"), "full_name", min_len=2, max_len=120)
    role = parse_enum(body.get("role"), "role", USER_ROLES, default="viewer")
    assert password is not None and full_name is not None and role is not None
    created = AdminService(get_db()).create_user(
        username=username,
        email=email,
        password=password,
        full_name=full_name,
        role=role,
        actor_id=get_current_user_id(),
        req_meta=get_request_meta(),
    )
    return success_response(data=created, message="User created.", status_code=201)


@admin_bp.route("/users/<int:user_id>", methods=["PATCH"])
@roles_required("admin")
def update_user(user_id: int):
    body = get_json_body()
    fields: dict = {}
    if "full_name" in body:
        fields["full_name"] = parse_string(body["full_name"], "full_name", min_len=2, max_len=120)
    if "role" in body:
        fields["role"] = parse_enum(body["role"], "role", USER_ROLES)
    if "is_active" in body:
        fields["is_active"] = parse_bool(body["is_active"], "is_active")
    actor_id = get_current_user_id()
    assert actor_id is not None
    updated = AdminService(get_db()).update_user(user_id, fields, actor_id, get_request_meta())
    return success_response(data=updated, message="User updated.")


@admin_bp.route("/users/<int:user_id>", methods=["DELETE"])
@roles_required("admin")
def delete_user(user_id: int):
    actor_id = get_current_user_id()
    assert actor_id is not None
    result = AdminService(get_db()).delete_user(user_id, actor_id, get_request_meta())
    return success_response(data=result, message="User deleted (historical audit records preserved).")


# --- Database Record Browser ---
@admin_bp.route("/records/<string:table_name>", methods=["GET"])
@roles_required("admin")
def browse_records(table_name: str):
    page, per_page = parse_pagination(default_per_page=15, max_per_page=50)
    data = AdminService(get_db()).browse_records(table_name, page, per_page)
    return paginated_response(
        data["rows"],
        data["total"],
        page,
        per_page,
        message=f"Records loaded from {table_name}.",
        extra_meta={"table": data["table"], "columns": data["columns"]},
    )


# --- Reports (CSV & PDF) ---
@admin_bp.route("/reports/<string:report_type>", methods=["GET"])
@roles_required("admin")
def download_report(report_type: str):
    fmt = parse_enum(request.args.get("format", "csv"), "format", REPORT_FORMATS, default="csv") or "csv"
    location_id = parse_int(request.args.get("location_id"), "location_id", min_val=1, allow_none=True)
    start = parse_datetime(request.args.get("start"), "start", allow_none=True)
    end = parse_datetime(request.args.get("end"), "end", allow_none=True)
    actor_id = get_current_user_id()
    assert actor_id is not None
    payload, mimetype, filename = AdminService(get_db()).generate_report(
        report_type=report_type,
        fmt=fmt,
        actor_id=actor_id,
        req_meta=get_request_meta(),
        location_id=location_id,
        start=start,
        end=end,
    )
    return Response(
        payload,
        mimetype=mimetype,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# --- Config ---
@admin_bp.route("/config", methods=["GET"])
@roles_required("admin")
def list_config():
    return success_response(data=AdminService(get_db()).list_config(), message="Configuration loaded.")


@admin_bp.route("/config/<string:config_key>", methods=["PUT"])
@roles_required("admin")
def update_config(config_key: str):
    body = get_json_body()
    if "config_value" not in body:
        require_fields(body, ("config_value",))
    actor_id = get_current_user_id()
    assert actor_id is not None
    updated = AdminService(get_db()).update_config(config_key, body["config_value"], actor_id, get_request_meta())
    return success_response(data=updated, message="Configuration updated.")


# --- Audit Logs ---
@admin_bp.route("/logs", methods=["GET"])
@roles_required("admin")
def list_logs():
    page, per_page = parse_pagination()
    action = parse_string(request.args.get("action"), "action", min_len=1, max_len=100, allow_none=True)
    entity_type = parse_string(request.args.get("entity_type"), "entity_type", min_len=1, max_len=64, allow_none=True)
    user_id = parse_int(request.args.get("user_id"), "user_id", min_val=1, allow_none=True)
    status = parse_enum(request.args.get("status"), "status", LOG_STATUSES, allow_none=True)
    items, total = AdminService(get_db()).list_logs(
        page, per_page, action=action, entity_type=entity_type, user_id=user_id, status=status
    )
    return paginated_response(items, total, page, per_page, message="Admin logs loaded.")


# --- Flood History ---
@admin_bp.route("/history", methods=["GET"])
@login_required
def list_history():
    page, per_page = parse_pagination()
    location_id = parse_int(request.args.get("location_id"), "location_id", min_val=1, allow_none=True)
    severity = parse_enum(request.args.get("severity"), "severity", HISTORY_SEVERITIES, allow_none=True)
    start_date = parse_date(request.args.get("start_date"), "start_date", allow_none=True)
    end_date = parse_date(request.args.get("end_date"), "end_date", allow_none=True)
    items, total = AdminService(get_db()).list_history(
        page, per_page, location_id=location_id, severity=severity, start_date=start_date, end_date=end_date
    )
    return paginated_response(items, total, page, per_page, message="Flood history loaded.")


@admin_bp.route("/history", methods=["POST"])
@roles_required("admin", "operator")
def create_history():
    body = get_json_body()
    require_fields(body, ("location_id", "event_date", "severity"))
    payload = {
        "location_id": parse_int(body.get("location_id"), "location_id", min_val=1),
        "event_date": parse_date(body.get("event_date"), "event_date"),
        "peak_rainfall_mm_hr": parse_float(body.get("peak_rainfall_mm_hr"), "peak_rainfall_mm_hr", min_val=0.0, default=0.0),
        "total_rainfall_mm": parse_float(body.get("total_rainfall_mm"), "total_rainfall_mm", min_val=0.0, default=0.0),
        "peak_water_depth_cm": parse_float(body.get("peak_water_depth_cm"), "peak_water_depth_cm", min_val=0.0, default=0.0),
        "duration_minutes": parse_int(body.get("duration_minutes"), "duration_minutes", min_val=0, default=0),
        "severity": parse_enum(body.get("severity"), "severity", HISTORY_SEVERITIES),
        "affected_area_sqkm": parse_float(body.get("affected_area_sqkm"), "affected_area_sqkm", min_val=0.0, allow_none=True),
        "casualties": parse_int(body.get("casualties"), "casualties", min_val=0, default=0),
        "damage_estimate_usd": parse_float(body.get("damage_estimate_usd"), "damage_estimate_usd", min_val=0.0, allow_none=True),
        "notes": parse_string(body.get("notes"), "notes", min_len=1, max_len=4000, allow_none=True),
        "source": parse_string(body.get("source"), "source", min_len=1, max_len=100, allow_none=True),
    }
    created = AdminService(get_db()).create_history_event(payload, get_current_user_id(), get_request_meta())
    return success_response(data=created, message="Flood history event recorded.", status_code=201)


# --- Database Status ---
@admin_bp.route("/db-status", methods=["GET"])
@roles_required("admin")
def db_status():
    return success_response(
        data=AdminService(get_db()).get_db_status(),
        message="Database schema inspection completed.",
    )
