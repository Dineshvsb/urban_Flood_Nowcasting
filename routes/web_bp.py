"""Browser UI and session-authenticated routes for Urban Flood Nowcasting System."""

from __future__ import annotations

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from database.connection import get_db
from services.auth_service import AuthService
from utils.csrf import rotate_csrf_token
from utils.exceptions import AppError, ConflictError, DatabaseError, UnauthorizedError, ValidationError
from utils.security import (
    get_current_user,
    get_request_meta,
    safe_redirect_target,
    web_login_required,
    web_roles_required,
)
from utils.validators import parse_email, parse_string, parse_username

web_bp = Blueprint("web", __name__)


def _user_context() -> dict | None:
    """Safely fetch active session user summary for template rendering."""
    try:
        user = get_current_user()
    except UnauthorizedError:
        return None
    if not user:
        return None
    initials = "".join(part[0].upper() for part in str(user.get("username", "U")).replace("_", " ").replace("-", " ").split()[:2])
    return {
        "user_id": user.get("user_id"),
        "username": user.get("username", ""),
        "full_name": session.get("full_name") or user.get("username", ""),
        "email": session.get("email") or "",
        "role": str(user.get("role", "viewer")).lower(),
        "initials": initials or "U",
    }


def _establish_session(user: dict, remember: bool) -> None:
    """Prevent session fixation by clearing before setting authenticated claims."""
    session.clear()
    session.permanent = bool(remember)
    session["user_id"] = int(user["id"])
    session["username"] = user["username"]
    session["full_name"] = user.get("full_name") or user["username"]
    session["email"] = user.get("email") or ""
    session["role"] = str(user.get("role", "viewer")).lower()
    rotate_csrf_token()


@web_bp.route("/", methods=["GET"])
def landing():
    return render_template("landing.html", active_page="landing", current_user=_user_context())


@web_bp.route("/login", methods=["GET", "POST"])
def login():
    existing = _user_context()
    next_url = request.args.get("next") or request.form.get("next") or ""
    if request.method == "GET" and existing:
        dest = "web.admin_dashboard" if existing["role"] == "admin" else "web.dashboard"
        return redirect(safe_redirect_target(next_url, fallback_endpoint=dest))

    error_message: str | None = None
    identifier = ""
    remember = False

    if request.method == "POST":
        identifier = (request.form.get("identifier") or "").strip()
        password = request.form.get("password") or ""
        remember = request.form.get("remember_me") in {"on", "true", "1", "yes"}
        if not identifier or not password:
            error_message = "Please enter both your email/username and password."
        else:
            req_meta = get_request_meta()
            try:
                result = AuthService(get_db()).authenticate(
                    identifier,
                    password,
                    ip_address=req_meta.get("ip_address"),
                    user_agent=req_meta.get("user_agent"),
                )
                _establish_session(result["user"], remember=remember)
                flash(f"Welcome back, {result['user']['full_name']}.", "success")
                dest = "web.admin_dashboard" if result["user"]["role"] == "admin" else "web.dashboard"
                return redirect(safe_redirect_target(next_url, fallback_endpoint=dest))
            except (UnauthorizedError, DatabaseError) as exc:
                error_message = exc.message
            except AppError as exc:
                error_message = exc.message

    return render_template(
        "auth/login.html",
        active_page="login",
        current_user=existing,
        error_message=error_message,
        form_identifier=identifier,
        form_remember=remember,
        next_url=next_url,
    )


@web_bp.route("/register", methods=["GET", "POST"])
def register():
    existing = _user_context()
    if request.method == "GET" and existing:
        return redirect(url_for("web.dashboard"))

    error_message: str | None = None
    field_errors: dict[str, str] = {}
    form_data = {"full_name": "", "username": "", "email": ""}

    if request.method == "POST":
        raw_name = request.form.get("full_name", "")
        raw_user = request.form.get("username", "")
        raw_email = request.form.get("email", "")
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm_password") or ""
        form_data = {
            "full_name": raw_name.strip(),
            "username": raw_user.strip(),
            "email": raw_email.strip(),
        }

        try:
            full_name = parse_string(raw_name, "full_name", min_len=2, max_len=120)
        except ValidationError as exc:
            field_errors["full_name"] = exc.message
            full_name = None

        try:
            username = parse_username(raw_user)
        except ValidationError as exc:
            field_errors["username"] = exc.message
            username = None

        try:
            email = parse_email(raw_email)
        except ValidationError as exc:
            field_errors["email"] = exc.message
            email = None

        if len(password) < 8:
            field_errors["password"] = "Password must be at least 8 characters long."
        if password != confirm:
            field_errors["confirm_password"] = "Passwords do not match."

        if not field_errors and full_name and username and email:
            req_meta = get_request_meta()
            try:
                user = AuthService(get_db()).register_user(
                    full_name=full_name,
                    username=username,
                    email=email,
                    password=password,
                    confirm_password=confirm,
                    ip_address=req_meta.get("ip_address"),
                    user_agent=req_meta.get("user_agent"),
                )
                _establish_session(user, remember=False)
                flash("Account created successfully. Welcome to Urban Flood Intelligence.", "success")
                return redirect(url_for("web.dashboard"))
            except (ConflictError, ValidationError, DatabaseError) as exc:
                error_message = exc.message
        else:
            error_message = "Please fix the highlighted registration fields."

    return render_template(
        "auth/register.html",
        active_page="register",
        current_user=existing,
        error_message=error_message,
        field_errors=field_errors,
        form_data=form_data,
    )


@web_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    rotate_csrf_token()
    flash("You have been signed out securely.", "info")
    return redirect(url_for("web.login"))


@web_bp.route("/dashboard", methods=["GET"])
@web_login_required
def dashboard():
    return render_template(
        "dashboard/user_dashboard.html",
        active_page="dashboard",
        page_title="Disaster Operations Dashboard",
        page_subtitle="Coupled rainfall, drainage capacity, and real-time flood risk overview.",
        current_user=_user_context(),
    )


@web_bp.route("/map", methods=["GET"])
@web_login_required
def gis_map_view():
    return render_template(
        "pages/gis_map.html",
        active_page="map",
        page_title="GIS Flood Monitoring Map",
        page_subtitle="Live Leaflet.js & OpenStreetMap basin risk markers across Coimbatore.",
        current_user=_user_context(),
    )


@web_bp.route("/locations", methods=["GET"])
@web_login_required
def locations_view():
    return render_template(
        "pages/module_view.html",
        active_page="locations",
        module_key="locations",
        page_title="Monitoring Zones",
        page_subtitle="Spatial stations, elevation baselines, impervious ratios, and drainage thresholds.",
        api_endpoint="/api/v1/locations",
        current_user=_user_context(),
    )


@web_bp.route("/locations/<int:location_id>", methods=["GET"])
@web_login_required
def location_detail_view(location_id: int):
    return render_template(
        "pages/location_detail.html",
        active_page="locations",
        location_id=location_id,
        page_title="Location Details",
        page_subtitle="Complete spatial telemetry, latest prediction, and related flood alerts.",
        current_user=_user_context(),
    )


@web_bp.route("/rainfall", methods=["GET"])
@web_login_required
def rainfall_view():
    return render_template(
        "pages/rainfall_monitoring.html",
        active_page="rainfall",
        page_title="Rainfall Monitoring",
        page_subtitle="Measurements, Open-Meteo live precipitation sync, charts, and CSV export.",
        current_user=_user_context(),
    )


@web_bp.route("/drainage", methods=["GET"])
@web_login_required
def drainage_view():
    return render_template(
        "pages/drainage_monitoring.html",
        active_page="drainage",
        page_title="Drainage Monitoring",
        page_subtitle="Water-level gauges, flow-rate indicators, blockage status, and condition alerts.",
        current_user=_user_context(),
    )


@web_bp.route("/predictions", methods=["GET"])
@web_login_required
def predictions_view():
    return render_template(
        "pages/prediction_engine.html",
        active_page="predictions",
        page_title="ML Flood Prediction Engine",
        page_subtitle="Interactive probability gauge, contributing factor explanations, and model version tracking.",
        current_user=_user_context(),
    )


@web_bp.route("/alerts", methods=["GET"])
@web_login_required
def alerts_view():
    return render_template(
        "pages/alerts_center.html",
        active_page="alerts",
        page_title="Flood Alert Center",
        page_subtitle="Automated risk triggers, alert details, resolution workflow, and notification history.",
        current_user=_user_context(),
    )


@web_bp.route("/weather", methods=["GET"])
@web_login_required
def weather_view():
    return render_template(
        "pages/module_view.html",
        active_page="weather",
        module_key="weather",
        page_title="Weather Context",
        page_subtitle="Barometric pressure, humidity, cloud cover, and wind observations by basin.",
        api_endpoint="/api/v1/weather/latest",
        current_user=_user_context(),
    )


@web_bp.route("/profile", methods=["GET", "POST"])
@web_login_required
def profile():
    user = _user_context()
    assert user is not None
    profile_error: str | None = None
    profile_success: str | None = None

    if request.method == "POST":
        current_password = request.form.get("current_password") or ""
        new_password = request.form.get("new_password") or ""
        confirm_password = request.form.get("confirm_password") or ""
        req_meta = get_request_meta()
        try:
            AuthService(get_db()).change_password(
                user_id=int(user["user_id"]),
                current_password=current_password,
                new_password=new_password,
                confirm_password=confirm_password,
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
            )
            profile_success = "Password updated successfully."
            flash("Your password has been updated.", "success")
        except (UnauthorizedError, ValidationError, DatabaseError) as exc:
            profile_error = exc.message

    return render_template(
        "pages/profile.html",
        active_page="profile",
        page_title="Account & Security",
        page_subtitle="Inspect role permissions, active session status, and update your password.",
        current_user=user,
        profile_error=profile_error,
        profile_success=profile_success,
    )


@web_bp.route("/admin", methods=["GET"])
@web_roles_required("admin")
def admin_dashboard():
    return render_template(
        "dashboard/admin_dashboard.html",
        active_page="admin",
        page_title="Admin Command Center",
        page_subtitle="System health, user RBAC governance, threshold tuning, and audit trail.",
        current_user=_user_context(),
    )


@web_bp.route("/admin/users", methods=["GET"])
@web_roles_required("admin")
def admin_users_view():
    return render_template(
        "dashboard/admin_dashboard.html",
        active_page="admin_users",
        admin_focus="users",
        page_title="User & Role Management",
        page_subtitle="Create accounts, manage role assignments, and safeguard active administrators.",
        current_user=_user_context(),
    )


@web_bp.route("/admin/config", methods=["GET"])
@web_roles_required("admin")
def admin_config_view():
    return render_template(
        "dashboard/admin_dashboard.html",
        active_page="admin_config",
        admin_focus="config",
        page_title="System Configuration",
        page_subtitle="Tune rainfall-drainage weights, alert thresholds, and cooldown windows.",
        current_user=_user_context(),
    )


@web_bp.route("/admin/reports", methods=["GET"])
@web_roles_required("admin")
def admin_reports_view():
    return render_template(
        "dashboard/admin_dashboard.html",
        active_page="admin_reports",
        admin_focus="reports",
        page_title="Reports & Exports",
        page_subtitle="Export live MySQL rainfall, drainage, prediction, alert, and location summary reports in CSV or PDF.",
        current_user=_user_context(),
    )


@web_bp.route("/admin/logs", methods=["GET"])
@web_roles_required("admin")
def admin_logs_view():
    return render_template(
        "dashboard/admin_dashboard.html",
        active_page="admin_logs",
        admin_focus="logs",
        page_title="Security Audit Logs",
        page_subtitle="Inspect authentication events, configuration edits, and alert transitions.",
        current_user=_user_context(),
    )


@web_bp.route("/admin/history", methods=["GET"])
@web_roles_required("admin", "operator")
def admin_history_view():
    return render_template(
        "pages/module_view.html",
        active_page="admin_history",
        module_key="history",
        page_title="Flood History Archive",
        page_subtitle="Historical flood events, peak rainfall, depth records, and impact summaries.",
        api_endpoint="/api/v1/admin/history",
        current_user=_user_context(),
    )
