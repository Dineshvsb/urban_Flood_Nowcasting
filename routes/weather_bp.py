"""Weather API blueprint."""

from __future__ import annotations

from flask import Blueprint, current_app, request

from database.connection import get_db
from services.weather_service import WeatherService
from utils.responses import paginated_response, success_response
from utils.security import read_auth_optional, roles_required
from utils.validators import (
    get_json_body,
    parse_bool,
    parse_datetime,
    parse_enum,
    parse_float,
    parse_int,
    parse_pagination,
    parse_string,
    require_fields,
)

weather_bp = Blueprint("weather", __name__, url_prefix="/api/v1/weather")
WEATHER_SOURCES = frozenset({"open-meteo", "openweather", "sensor", "manual", "simulated"})


def _weather_service() -> WeatherService:
    return WeatherService(
        get_db(),
        external_enabled=bool(current_app.config.get("WEATHER_EXTERNAL_ENABLED", False)),
        request_timeout=int(current_app.config.get("WEATHER_REQUEST_TIMEOUT", 5)),
        api_url=str(current_app.config.get("WEATHER_API_URL", "https://api.open-meteo.com/v1/forecast")),
    )


@weather_bp.route("", methods=["GET"])
@read_auth_optional
def list_weather():
    page, per_page = parse_pagination()
    location_id = parse_int(request.args.get("location_id"), "location_id", min_val=1, allow_none=True)
    source = parse_enum(request.args.get("source"), "source", WEATHER_SOURCES, allow_none=True)
    start = parse_datetime(request.args.get("start"), "start", allow_none=True)
    end = parse_datetime(request.args.get("end"), "end", allow_none=True)
    items, total = _weather_service().list_observations(
        page, per_page, location_id=location_id, source=source, start=start, end=end
    )
    return paginated_response(items, total, page, per_page, message="Weather observations loaded.")


@weather_bp.route("/latest", methods=["GET"])
@read_auth_optional
def latest_weather():
    return success_response(
        data=_weather_service().get_latest_per_location(),
        message="Latest weather observations loaded.",
    )


@weather_bp.route("/live/<int:location_id>", methods=["GET"])
@read_auth_optional
def live_weather(location_id: int):
    persist = parse_bool(request.args.get("persist"), "persist", default=False)
    return success_response(
        data=_weather_service().fetch_live_or_cached(location_id, persist=persist),
        message="Weather observation retrieved.",
    )


@weather_bp.route("", methods=["POST"])
@roles_required("admin", "operator")
def create_weather():
    body = get_json_body()
    require_fields(body, ("location_id",))
    payload = {
        "location_id": parse_int(body.get("location_id"), "location_id", min_val=1),
        "temperature_c": parse_float(body.get("temperature_c"), "temperature_c", min_val=-80.0, max_val=65.0, allow_none=True),
        "humidity_pct": parse_float(body.get("humidity_pct"), "humidity_pct", min_val=0.0, max_val=100.0, allow_none=True),
        "pressure_hpa": parse_float(body.get("pressure_hpa"), "pressure_hpa", min_val=800.0, max_val=1100.0, allow_none=True),
        "wind_speed_kmh": parse_float(body.get("wind_speed_kmh"), "wind_speed_kmh", min_val=0.0, max_val=500.0, allow_none=True),
        "wind_direction_deg": parse_int(body.get("wind_direction_deg"), "wind_direction_deg", min_val=0, max_val=360, allow_none=True),
        "cloud_cover_pct": parse_float(body.get("cloud_cover_pct"), "cloud_cover_pct", min_val=0.0, max_val=100.0, allow_none=True),
        "condition_text": parse_string(body.get("condition_text"), "condition_text", min_len=1, max_len=100, allow_none=True),
        "source": parse_enum(body.get("source"), "source", WEATHER_SOURCES, default="manual"),
        "observed_at": parse_datetime(body.get("observed_at"), "observed_at", default_now=True),
    }
    created = _weather_service().create_observation(payload)
    return success_response(data=created, message="Weather observation recorded.", status_code=201)
