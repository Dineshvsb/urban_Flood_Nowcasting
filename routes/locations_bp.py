"""Locations API blueprint."""

from __future__ import annotations

from flask import Blueprint, request

from database.connection import get_db
from services.location_service import LocationService
from utils.responses import paginated_response, success_response
from utils.security import get_current_user_id, get_request_meta, read_auth_optional, roles_required
from utils.validators import (
    get_json_body,
    parse_bool,
    parse_code,
    parse_float,
    parse_int,
    parse_pagination,
    parse_string,
    require_fields,
)

locations_bp = Blueprint("locations", __name__, url_prefix="/api/v1/locations")


@locations_bp.route("", methods=["GET"])
@read_auth_optional
def list_locations():
    page, per_page = parse_pagination()
    district = parse_string(request.args.get("district"), "district", min_len=1, max_len=120, allow_none=True)
    search = parse_string(request.args.get("q"), "q", min_len=1, max_len=120, allow_none=True)
    raw_active = request.args.get("is_active")
    is_active = parse_bool(raw_active, "is_active") if raw_active not in (None, "") else None
    items, total = LocationService(get_db()).list_locations(
        page, per_page, district=district, is_active=is_active, search=search
    )
    return paginated_response(items, total, page, per_page, message="Locations loaded.")


@locations_bp.route("/<int:location_id>", methods=["GET"])
@read_auth_optional
def get_location(location_id: int):
    detail = LocationService(get_db()).get_location_detail(location_id)
    return success_response(data=detail, message="Location detail loaded.")


@locations_bp.route("", methods=["POST"])
@roles_required("admin", "operator")
def create_location():
    body = get_json_body()
    require_fields(body, ("code", "name", "latitude", "longitude"))
    payload = {
        "code": parse_code(body.get("code"), "code"),
        "name": parse_string(body.get("name"), "name", min_len=2, max_len=120),
        "district": parse_string(body.get("district"), "district", min_len=1, max_len=120, allow_none=True),
        "latitude": parse_float(body.get("latitude"), "latitude", min_val=-90.0, max_val=90.0),
        "longitude": parse_float(body.get("longitude"), "longitude", min_val=-180.0, max_val=180.0),
        "elevation_m": parse_float(body.get("elevation_m"), "elevation_m", min_val=-500.0, max_val=9000.0, default=0.0),
        "impervious_ratio": parse_float(body.get("impervious_ratio"), "impervious_ratio", min_val=0.0, max_val=1.0, default=0.65),
        "drainage_capacity_lps": parse_float(body.get("drainage_capacity_lps"), "drainage_capacity_lps", min_val=0.01, default=1000.0),
        "warning_water_level_cm": parse_float(body.get("warning_water_level_cm"), "warning_water_level_cm", min_val=0.0, default=30.0),
        "critical_water_level_cm": parse_float(body.get("critical_water_level_cm"), "critical_water_level_cm", min_val=0.0, default=60.0),
        "population_exposed": parse_int(body.get("population_exposed"), "population_exposed", min_val=0, default=0),
        "is_active": parse_bool(body.get("is_active"), "is_active", default=True),
    }
    created = LocationService(get_db()).create_location(payload, get_current_user_id(), get_request_meta())
    return success_response(data=created, message="Location created.", status_code=201)


@locations_bp.route("/<int:location_id>", methods=["PUT"])
@roles_required("admin", "operator")
def update_location(location_id: int):
    body = get_json_body()
    fields: dict = {}
    if "name" in body:
        fields["name"] = parse_string(body["name"], "name", min_len=2, max_len=120)
    if "district" in body:
        fields["district"] = parse_string(body["district"], "district", min_len=1, max_len=120, allow_none=True)
    if "latitude" in body:
        fields["latitude"] = parse_float(body["latitude"], "latitude", min_val=-90.0, max_val=90.0)
    if "longitude" in body:
        fields["longitude"] = parse_float(body["longitude"], "longitude", min_val=-180.0, max_val=180.0)
    if "elevation_m" in body:
        fields["elevation_m"] = parse_float(body["elevation_m"], "elevation_m", min_val=-500.0, max_val=9000.0)
    if "impervious_ratio" in body:
        fields["impervious_ratio"] = parse_float(body["impervious_ratio"], "impervious_ratio", min_val=0.0, max_val=1.0)
    if "drainage_capacity_lps" in body:
        fields["drainage_capacity_lps"] = parse_float(body["drainage_capacity_lps"], "drainage_capacity_lps", min_val=0.01)
    if "warning_water_level_cm" in body:
        fields["warning_water_level_cm"] = parse_float(body["warning_water_level_cm"], "warning_water_level_cm", min_val=0.0)
    if "critical_water_level_cm" in body:
        fields["critical_water_level_cm"] = parse_float(body["critical_water_level_cm"], "critical_water_level_cm", min_val=0.0)
    if "population_exposed" in body:
        fields["population_exposed"] = parse_int(body["population_exposed"], "population_exposed", min_val=0)
    if "is_active" in body:
        fields["is_active"] = parse_bool(body["is_active"], "is_active")

    updated = LocationService(get_db()).update_location(location_id, fields, get_current_user_id(), get_request_meta())
    return success_response(data=updated, message="Location updated.")


@locations_bp.route("/<int:location_id>", methods=["DELETE"])
@roles_required("admin")
def deactivate_location(location_id: int):
    updated = LocationService(get_db()).deactivate_location(location_id, get_current_user_id(), get_request_meta())
    return success_response(data=updated, message="Location deactivated (records preserved).")
