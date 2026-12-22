"""Drainage API blueprint: CRUD, condition classification, charts, search/filter/sort, CSV export."""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, Response, request

from database.connection import get_db
from services.drainage_service import DrainageService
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

drainage_bp = Blueprint("drainage", __name__, url_prefix="/api/v1/drainage")
PUMP_STATUSES = frozenset({"off", "auto", "active", "fault", "maintenance"})
SENSOR_STATUSES = frozenset({"online", "degraded", "offline", "maintenance"})
BLOCKAGE_STATUSES = frozenset({"clear", "partial", "blocked"})
CONDITIONS = frozenset({"normal", "warning", "critical", "blocked"})
DRAINAGE_SORT_FIELDS = frozenset(
    {"recorded_at", "water_level_cm", "flow_rate_lps", "capacity_utilization_pct", "blockage_pct", "location_code"}
)
SORT_DIRS = frozenset({"asc", "desc"})


def _validate_drainage_row(item: dict) -> dict:
    require_fields(item, ("location_id", "water_level_cm", "flow_rate_lps"))
    return {
        "location_id": parse_int(item.get("location_id"), "location_id", min_val=1),
        "water_level_cm": parse_float(item.get("water_level_cm"), "water_level_cm", min_val=0.0, max_val=2000.0),
        "flow_rate_lps": parse_float(item.get("flow_rate_lps"), "flow_rate_lps", min_val=0.0),
        "capacity_utilization_pct": parse_float(
            item.get("capacity_utilization_pct"),
            "capacity_utilization_pct",
            min_val=0.0,
            max_val=500.0,
            allow_none=True,
        ),
        "blockage_pct": parse_float(item.get("blockage_pct"), "blockage_pct", min_val=0.0, max_val=100.0, default=0.0),
        "blockage_status": parse_enum(item.get("blockage_status"), "blockage_status", BLOCKAGE_STATUSES, allow_none=True),
        "pump_status": parse_enum(item.get("pump_status"), "pump_status", PUMP_STATUSES, default="auto"),
        "sensor_status": parse_enum(item.get("sensor_status"), "sensor_status", SENSOR_STATUSES, default="online"),
        "remarks": parse_string(item.get("remarks"), "remarks", min_len=1, max_len=500, allow_none=True),
        "recorded_at": parse_datetime(item.get("recorded_at"), "recorded_at", default_now=True),
    }


@drainage_bp.route("", methods=["GET"])
@read_auth_optional
def list_drainage():
    page, per_page = parse_pagination()
    location_id = parse_int(request.args.get("location_id"), "location_id", min_val=1, allow_none=True)
    sensor_status = parse_enum(request.args.get("sensor_status"), "sensor_status", SENSOR_STATUSES, allow_none=True)
    pump_status = parse_enum(request.args.get("pump_status"), "pump_status", PUMP_STATUSES, allow_none=True)
    blockage_status = parse_enum(request.args.get("blockage_status"), "blockage_status", BLOCKAGE_STATUSES, allow_none=True)
    condition = parse_enum(request.args.get("condition"), "condition", CONDITIONS, allow_none=True)
    start = parse_datetime(request.args.get("start"), "start", allow_none=True)
    end = parse_datetime(request.args.get("end"), "end", allow_none=True)
    search = parse_string(request.args.get("q"), "q", min_len=1, max_len=120, allow_none=True)
    sort_by = parse_enum(request.args.get("sort_by"), "sort_by", DRAINAGE_SORT_FIELDS, default="recorded_at") or "recorded_at"
    sort_dir = parse_enum(request.args.get("sort_dir"), "sort_dir", SORT_DIRS, default="desc") or "desc"
    items, total = DrainageService(get_db()).list_readings(
        page,
        per_page,
        location_id=location_id,
        sensor_status=sensor_status,
        pump_status=pump_status,
        blockage_status=blockage_status,
        condition=condition,
        start=start,
        end=end,
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return paginated_response(items, total, page, per_page, message="Drainage readings loaded.")


@drainage_bp.route("/latest", methods=["GET"])
@read_auth_optional
def latest_drainage():
    return success_response(
        data=DrainageService(get_db()).get_latest_per_location(),
        message="Latest drainage readings loaded.",
    )


@drainage_bp.route("/critical", methods=["GET"])
@read_auth_optional
def critical_drainage():
    return success_response(
        data=DrainageService(get_db()).get_critical_locations(),
        message="Critical drainage locations loaded.",
    )


@drainage_bp.route("/charts", methods=["GET"])
@read_auth_optional
def drainage_charts():
    location_id = parse_int(request.args.get("location_id"), "location_id", min_val=1, allow_none=True)
    start = parse_datetime(request.args.get("start"), "start", allow_none=True)
    end = parse_datetime(request.args.get("end"), "end", allow_none=True)
    return success_response(
        data=DrainageService(get_db()).get_charts(location_id=location_id, start=start, end=end),
        message="Drainage chart datasets loaded.",
    )


@drainage_bp.route("/export", methods=["GET"])
@read_auth_optional
def export_drainage():
    location_id = parse_int(request.args.get("location_id"), "location_id", min_val=1, allow_none=True)
    sensor_status = parse_enum(request.args.get("sensor_status"), "sensor_status", SENSOR_STATUSES, allow_none=True)
    pump_status = parse_enum(request.args.get("pump_status"), "pump_status", PUMP_STATUSES, allow_none=True)
    blockage_status = parse_enum(request.args.get("blockage_status"), "blockage_status", BLOCKAGE_STATUSES, allow_none=True)
    start = parse_datetime(request.args.get("start"), "start", allow_none=True)
    end = parse_datetime(request.args.get("end"), "end", allow_none=True)
    search = parse_string(request.args.get("q"), "q", min_len=1, max_len=120, allow_none=True)
    csv_text = DrainageService(get_db()).export_csv(
        location_id, sensor_status, pump_status, blockage_status, start, end, search
    )
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return Response(
        csv_text,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="drainage_records_{stamp}.csv"'},
    )


@drainage_bp.route("/<int:record_id>", methods=["GET"])
@read_auth_optional
def get_drainage(record_id: int):
    return success_response(
        data=DrainageService(get_db()).get_by_id(record_id),
        message="Drainage reading loaded.",
    )


@drainage_bp.route("", methods=["POST"])
@roles_required("admin", "operator")
def create_drainage():
    payload = _validate_drainage_row(get_json_body())
    created = DrainageService(get_db()).create_reading(payload, get_current_user_id(), get_request_meta())
    return success_response(data=created, message="Drainage reading recorded.", status_code=201)


@drainage_bp.route("/<int:record_id>", methods=["PUT"])
@roles_required("admin", "operator")
def update_drainage(record_id: int):
    body = get_json_body()
    fields: dict = {}
    if "location_id" in body:
        fields["location_id"] = parse_int(body["location_id"], "location_id", min_val=1)
    if "water_level_cm" in body:
        fields["water_level_cm"] = parse_float(body["water_level_cm"], "water_level_cm", min_val=0.0, max_val=2000.0)
    if "flow_rate_lps" in body:
        fields["flow_rate_lps"] = parse_float(body["flow_rate_lps"], "flow_rate_lps", min_val=0.0)
    if "capacity_utilization_pct" in body:
        fields["capacity_utilization_pct"] = parse_float(
            body["capacity_utilization_pct"], "capacity_utilization_pct", min_val=0.0, max_val=500.0
        )
    if "blockage_pct" in body:
        fields["blockage_pct"] = parse_float(body["blockage_pct"], "blockage_pct", min_val=0.0, max_val=100.0)
    if "blockage_status" in body:
        fields["blockage_status"] = parse_enum(body["blockage_status"], "blockage_status", BLOCKAGE_STATUSES)
    if "pump_status" in body:
        fields["pump_status"] = parse_enum(body["pump_status"], "pump_status", PUMP_STATUSES)
    if "sensor_status" in body:
        fields["sensor_status"] = parse_enum(body["sensor_status"], "sensor_status", SENSOR_STATUSES)
    if "remarks" in body:
        fields["remarks"] = parse_string(body["remarks"], "remarks", min_len=1, max_len=500, allow_none=True)
    if "recorded_at" in body:
        fields["recorded_at"] = parse_datetime(body["recorded_at"], "recorded_at")
    updated = DrainageService(get_db()).update_reading(record_id, fields, get_current_user_id(), get_request_meta())
    return success_response(data=updated, message="Drainage reading updated.")


@drainage_bp.route("/<int:record_id>", methods=["DELETE"])
@roles_required("admin")
def delete_drainage(record_id: int):
    result = DrainageService(get_db()).delete_reading(record_id, get_current_user_id(), get_request_meta())
    return success_response(data=result, message="Drainage reading deleted.")


@drainage_bp.route("/bulk", methods=["POST"])
@roles_required("admin", "operator")
def bulk_create_drainage():
    body = get_json_body()
    raw_records = body.get("records")
    if not isinstance(raw_records, list):
        raise ValidationError("records must be a JSON array.")
    rows = [_validate_drainage_row(item if isinstance(item, dict) else {}) for item in raw_records]
    result = DrainageService(get_db()).bulk_create(rows, get_current_user_id())
    return success_response(data=result, message="Drainage readings ingested.", status_code=201)
