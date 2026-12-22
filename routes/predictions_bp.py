"""Predictions API blueprint: ML/prototype inference, persistence, model info, history, CSV report."""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, Response, request

from database.connection import get_db
from services.prediction_service import PredictionService
from utils.exceptions import ForbiddenError, UnauthorizedError
from utils.responses import paginated_response, success_response
from utils.security import (
    get_current_user,
    get_current_user_id,
    get_request_meta,
    read_auth_optional,
    roles_required,
)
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

predictions_bp = Blueprint("predictions", __name__, url_prefix="/api/v1/predictions")
RISK_LEVELS = frozenset({"low", "moderate", "high", "critical"})
BLOCKAGE_STATUSES = frozenset({"clear", "partial", "blocked"})


def _validate_prediction_inputs(body: dict) -> dict:
    require_fields(body, ("location_id", "rainfall_intensity", "water_level_cm", "flow_rate_lps"))
    return {
        "location_id": parse_int(body.get("location_id"), "location_id", min_val=1),
        "rainfall_intensity": parse_float(body.get("rainfall_intensity"), "rainfall_intensity", min_val=0.0, max_val=1000.0),
        "water_level_cm": parse_float(body.get("water_level_cm"), "water_level_cm", min_val=0.0, max_val=2000.0),
        "flow_rate_lps": parse_float(body.get("flow_rate_lps"), "flow_rate_lps", min_val=0.0),
        "blockage_status": parse_enum(body.get("blockage_status"), "blockage_status", BLOCKAGE_STATUSES, default="clear"),
        "blockage_pct": parse_float(body.get("blockage_pct"), "blockage_pct", min_val=0.0, max_val=100.0, allow_none=True),
        "historical_flood_count": parse_int(body.get("historical_flood_count"), "historical_flood_count", min_val=0, max_val=10000, allow_none=True),
        "horizon_minutes": parse_int(body.get("horizon_minutes", 60), "horizon_minutes", min_val=15, max_val=360, default=60),
    }


@predictions_bp.route("", methods=["GET"])
@read_auth_optional
def list_predictions():
    page, per_page = parse_pagination()
    location_id = parse_int(request.args.get("location_id"), "location_id", min_val=1, allow_none=True)
    risk_level = parse_enum(request.args.get("risk_level"), "risk_level", RISK_LEVELS, allow_none=True)
    model_version = parse_string(request.args.get("model_version"), "model_version", min_len=1, max_len=64, allow_none=True)
    start = parse_datetime(request.args.get("start"), "start", allow_none=True)
    end = parse_datetime(request.args.get("end"), "end", allow_none=True)
    items, total = PredictionService(get_db()).list_predictions(
        page,
        per_page,
        location_id=location_id,
        risk_level=risk_level,
        model_version=model_version,
        start=start,
        end=end,
    )
    return paginated_response(items, total, page, per_page, message="Flood predictions loaded.")


@predictions_bp.route("/latest", methods=["GET"])
@read_auth_optional
def latest_predictions():
    return success_response(
        data=PredictionService(get_db()).get_latest_per_location(),
        message="Latest flood predictions loaded.",
    )


@predictions_bp.route("/model-info", methods=["GET"])
@read_auth_optional
def model_info():
    return success_response(
        data=PredictionService(get_db()).get_model_info(),
        message="Prediction model metadata loaded.",
    )


@predictions_bp.route("/export", methods=["GET"])
@read_auth_optional
def export_predictions():
    location_id = parse_int(request.args.get("location_id"), "location_id", min_val=1, allow_none=True)
    risk_level = parse_enum(request.args.get("risk_level"), "risk_level", RISK_LEVELS, allow_none=True)
    csv_text = PredictionService(get_db()).export_csv(location_id=location_id, risk_level=risk_level)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return Response(
        csv_text,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="flood_predictions_report_{stamp}.csv"'},
    )


@predictions_bp.route("/<int:prediction_id>", methods=["GET"])
@read_auth_optional
def get_prediction(prediction_id: int):
    return success_response(
        data=PredictionService(get_db()).get_by_id(prediction_id),
        message="Flood prediction loaded.",
    )


@predictions_bp.route("/predict", methods=["POST"])
def predict_interactive():
    body = get_json_body()
    inputs = _validate_prediction_inputs(body)
    save = parse_bool(body.get("save"), "save", default=False)
    if save:
        user = get_current_user()
        if not user:
            raise UnauthorizedError("Sign in as operator or admin to save predictions to MySQL.")
        if str(user.get("role", "")).lower() not in {"admin", "operator"}:
            raise ForbiddenError("Only operator or admin accounts can persist predictions.")
    result = PredictionService(get_db()).predict_interactive(
        inputs,
        actor_id=get_current_user_id(),
        req_meta=get_request_meta(),
        save=save,
    )
    return success_response(
        data=result,
        message="Prediction saved to database." if save else "Prediction computed.",
        status_code=201 if save else 200,
    )


@predictions_bp.route("/save", methods=["POST"])
@roles_required("admin", "operator")
def save_prediction():
    body = get_json_body()
    inputs = _validate_prediction_inputs(body)
    result = PredictionService(get_db()).predict_interactive(
        inputs,
        actor_id=get_current_user_id(),
        req_meta=get_request_meta(),
        save=True,
    )
    return success_response(data=result, message="Prediction saved to MySQL.", status_code=201)


@predictions_bp.route("/run", methods=["POST"])
@roles_required("admin", "operator")
def run_prediction():
    body = get_json_body(required=False)
    location_id = parse_int(body.get("location_id"), "location_id", min_val=1, allow_none=True)
    horizon_minutes = parse_int(
        body.get("horizon_minutes", 60),
        "horizon_minutes",
        min_val=15,
        max_val=360,
        default=60,
    )
    result = PredictionService(get_db()).run_nowcast(
        horizon_minutes=horizon_minutes or 60,
        actor_id=get_current_user_id(),
        req_meta=get_request_meta(),
        location_id=location_id,
    )
    return success_response(data=result, message="Flood nowcast completed.", status_code=201)
