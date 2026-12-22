"""Rainfall API blueprint: CRUD, search/filter/sort, 4 chart series, CSV export, Open-Meteo sync."""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, Response, current_app, request

from database.connection import get_db
from services.rainfall_service import RainfallService
from services.weather_service import WeatherService
from utils.exceptions import ValidationError
from utils.responses import paginated_response, success_response
from utils.security import get_current_user_id, get_request_meta, read_auth_optional, roles_required
from utils.validators import (
    get_json_body,
    parse_datetime,
    parse_enum,
    parse_float,
    parse_int,
    parse_pagination,
    parse_string,
    require_fields,
)

rainfall_bp = Blueprint("rainfall", __name__, url_prefix="/api/v1/rainfall")
RAINFALL_SOURCES = frozenset({"sensor", "radar", "api", "manual", "simulated"})
RAINFALL_SORT_FIELDS = frozenset(
    {"recorded_at", "rainfall_mm_hr", "rainfall_1h_mm", "rainfall_24h_mm", "source", "location_code"}
)
SORT_DIRS = frozenset({"asc", "desc"})


def _validate_rainfall_row(item: dict) -> dict:
    # Support rainfall_mm as a convenient alias for rainfall_mm_hr.
    normalized = dict(item)
    if "rainfall_mm_hr" not in normalized and "rainfall_mm" in normalized:
        normalized["rainfall_mm_hr"] = normalized["rainfall_mm"]
    require_fields(normalized, ("location_id", "rainfall_mm_hr"))
    rain_rate = parse_float(normalized.get("rainfall_mm_hr"), "rainfall_mm_hr", min_val=0.0, max_val=1000.0)
    assert rain_rate is not None
    return {
        "location_id": parse_int(normalized.get("location_id"), "location_id", min_val=1),
        "rainfall_mm_hr": rain_rate,
        "rainfall_1h_mm": parse_float(normalized.get("rainfall_1h_mm"), "rainfall_1h_mm", min_val=0.0, default=rain_rate),
        "rainfall_3h_mm": parse_float(normalized.get("rainfall_3h_mm"), "rainfall_3h_mm", min_val=0.0, default=0.0),
        "rainfall_24h_mm": parse_float(normalized.get("rainfall_24h_mm"), "rainfall_24h_mm", min_val=0.0, default=0.0),
        "duration_min": parse_int(normalized.get("duration_min"), "duration_min", min_val=1, max_val=1440, default=60),
        "source": parse_enum(normalized.get("source"), "source", RAINFALL_SOURCES, default="manual"),
        "remarks": parse_string(normalized.get("remarks"), "remarks", min_len=1, max_len=500, allow_none=True),
        "recorded_at": parse_datetime(normalized.get("recorded_at"), "recorded_at", default_now=True),
    }


@rainfall_bp.route("", methods=["GET"])
@read_auth_optional
def list_rainfall():
    page, per_page = parse_pagination()
    location_id = parse_int(request.args.get("location_id"), "location_id", min_val=1, allow_none=True)
    source = parse_enum(request.args.get("source"), "source", RAINFALL_SOURCES, allow_none=True)
    start = parse_datetime(request.args.get("start"), "start", allow_none=True)
    end = parse_datetime(request.args.get("end"), "end", allow_none=True)
    search = parse_string(request.args.get("q"), "q", min_len=1, max_len=120, allow_none=True)
    sort_by = parse_enum(request.args.get("sort_by"), "sort_by", RAINFALL_SORT_FIELDS, default="recorded_at") or "recorded_at"
    sort_dir = parse_enum(request.args.get("sort_dir"), "sort_dir", SORT_DIRS, default="desc") or "desc"
    items, total = RainfallService(get_db()).list_readings(
        page,
        per_page,
        location_id=location_id,
        source=source,
        start=start,
        end=end,
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return paginated_response(items, total, page, per_page, message="Rainfall readings loaded.")


@rainfall_bp.route("/latest", methods=["GET"])
@read_auth_optional
def latest_rainfall():
    return success_response(
        data=RainfallService(get_db()).get_latest_per_location(),
        message="Latest rainfall readings loaded.",
    )


@rainfall_bp.route("/summary", methods=["GET"])
@read_auth_optional
def rainfall_summary():
    hours = parse_int(request.args.get("hours", 24), "hours", min_val=1, max_val=720, default=24)
    location_id = parse_int(request.args.get("location_id"), "location_id", min_val=1, allow_none=True)
    return success_response(
        data=RainfallService(get_db()).get_summary(hours=hours or 24, location_id=location_id),
        message="Rainfall summary loaded.",
    )


@rainfall_bp.route("/charts", methods=["GET"])
@read_auth_optional
def rainfall_charts():
    location_id = parse_int(request.args.get("location_id"), "location_id", min_val=1, allow_none=True)
    start = parse_datetime(request.args.get("start"), "start", allow_none=True)
    end = parse_datetime(request.args.get("end"), "end", allow_none=True)
    return success_response(
        data=RainfallService(get_db()).get_charts(location_id=location_id, start=start, end=end),
        message="Rainfall chart datasets loaded.",
    )


@rainfall_bp.route("/export", methods=["GET"])
@read_auth_optional
def export_rainfall():
    location_id = parse_int(request.args.get("location_id"), "location_id", min_val=1, allow_none=True)
    source = parse_enum(request.args.get("source"), "source", RAINFALL_SOURCES, allow_none=True)
    start = parse_datetime(request.args.get("start"), "start", allow_none=True)
    end = parse_datetime(request.args.get("end"), "end", allow_none=True)
    search = parse_string(request.args.get("q"), "q", min_len=1, max_len=120, allow_none=True)
    csv_text = RainfallService(get_db()).export_csv(location_id, source, start, end, search)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return Response(
        csv_text,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="rainfall_records_{stamp}.csv"'},
    )


@rainfall_bp.route("/sync-open-meteo", methods=["POST"])
@roles_required("admin", "operator")
def sync_open_meteo():
    body = get_json_body(required=False)
    location_id = parse_int(body.get("location_id"), "location_id", min_val=1, allow_none=True)
    ws = WeatherService(
        get_db(),
        external_enabled=bool(current_app.config.get("WEATHER_EXTERNAL_ENABLED", False)),
        request_timeout=int(current_app.config.get("WEATHER_REQUEST_TIMEOUT", 5)),
        api_url=str(current_app.config.get("WEATHER_API_URL", "https://api.open-meteo.com/v1/forecast")),
    )
    result = RainfallService(get_db()).sync_from_open_meteo(
        ws, actor_id=get_current_user_id(), location_id=location_id, req_meta=get_request_meta()
    )
    return success_response(data=result, message=result.get("message", "Open-Meteo precipitation sync completed."))


@rainfall_bp.route("/<int:record_id>", methods=["GET"])
@read_auth_optional
def get_rainfall(record_id: int):
    return success_response(
        data=RainfallService(get_db()).get_by_id(record_id),
        message="Rainfall reading loaded.",
    )


@rainfall_bp.route("", methods=["POST"])
@roles_required("admin", "operator")
def create_rainfall():
    payload = _validate_rainfall_row(get_json_body())
    created = RainfallService(get_db()).create_reading(payload, get_current_user_id(), get_request_meta())
    return success_response(data=created, message="Rainfall reading recorded.", status_code=201)


@rainfall_bp.route("/<int:record_id>", methods=["PUT"])
@roles_required("admin", "operator")
def update_rainfall(record_id: int):
    body = get_json_body()
    fields: dict = {}
    if "location_id" in body:
        fields["location_id"] = parse_int(body["location_id"], "location_id", min_val=1)
    if "rainfall_mm_hr" in body or "rainfall_mm" in body:
        raw_mm = body.get("rainfall_mm_hr", body.get("rainfall_mm"))
        fields["rainfall_mm_hr"] = parse_float(raw_mm, "rainfall_mm_hr", min_val=0.0, max_val=1000.0)
    if "rainfall_1h_mm" in body:
        fields["rainfall_1h_mm"] = parse_float(body["rainfall_1h_mm"], "rainfall_1h_mm", min_val=0.0)
    if "rainfall_3h_mm" in body:
        fields["rainfall_3h_mm"] = parse_float(body["rainfall_3h_mm"], "rainfall_3h_mm", min_val=0.0)
    if "rainfall_24h_mm" in body:
        fields["rainfall_24h_mm"] = parse_float(body["rainfall_24h_mm"], "rainfall_24h_mm", min_val=0.0)
    if "duration_min" in body:
        fields["duration_min"] = parse_int(body["duration_min"], "duration_min", min_val=1, max_val=1440)
    if "source" in body:
        fields["source"] = parse_enum(body["source"], "source", RAINFALL_SOURCES)
    if "remarks" in body:
        fields["remarks"] = parse_string(body["remarks"], "remarks", min_len=1, max_len=500, allow_none=True)
    if "recorded_at" in body:
        fields["recorded_at"] = parse_datetime(body["recorded_at"], "recorded_at")
    updated = RainfallService(get_db()).update_reading(record_id, fields, get_current_user_id(), get_request_meta())
    return success_response(data=updated, message="Rainfall reading updated.")


@rainfall_bp.route("/<int:record_id>", methods=["DELETE"])
@roles_required("admin")
def delete_rainfall(record_id: int):
    result = RainfallService(get_db()).delete_reading(record_id, get_current_user_id(), get_request_meta())
    return success_response(data=result, message="Rainfall reading deleted.")


@rainfall_bp.route("/bulk", methods=["POST"])
@roles_required("admin", "operator")
def bulk_create_rainfall():
    body = get_json_body()
    raw_records = body.get("records")
    if not isinstance(raw_records, list):
        raise ValidationError("records must be a JSON array.")
    rows = [_validate_rainfall_row(item if isinstance(item, dict) else {}) for item in raw_records]
    result = RainfallService(get_db()).bulk_create(rows, get_current_user_id())
    return success_response(data=result, message="Rainfall readings ingested.", status_code=201)
