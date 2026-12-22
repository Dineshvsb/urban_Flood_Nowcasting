"""Flood prediction service integrating Scikit-learn ML artifacts and honest prototype baseline."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Any

from database.connection import DatabaseManager
from ml.predictor import FloodPredictor, classify_probability_pct
from repositories.admin_repo import AdminRepository
from repositories.alert_repo import AlertRepository
from repositories.drainage_repo import DrainageRepository
from repositories.location_repo import LocationRepository
from repositories.prediction_repo import PredictionRepository
from repositories.rainfall_repo import RainfallRepository
from services.dashboard_service import _safe_csv_cell
from utils.exceptions import NotFoundError, ValidationError


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


class PredictionService:
    def __init__(self, db: DatabaseManager, predictor: FloodPredictor | None = None) -> None:
        self.db = db
        self.predictions = PredictionRepository(db)
        self.locations = LocationRepository(db)
        self.rainfall = RainfallRepository(db)
        self.drainage = DrainageRepository(db)
        self.alerts = AlertRepository(db)
        self.admin = AdminRepository(db)
        self.predictor = predictor or FloodPredictor()

    def _ml_thresholds(self, cursor: Any | None = None) -> tuple[dict[str, int], bool]:
        cfg = self.admin.get_config_map(cursor=cursor)
        low_max = max(0, min(98, int(float(cfg.get("ml_low_max_pct", 34)))))
        med_max = max(low_max + 1, min(99, int(float(cfg.get("ml_medium_max_pct", 69)))))
        force_proto = str(cfg.get("ml_model_mode", "auto")).strip().lower() == "prototype"
        return {"low_max_pct": low_max, "medium_max_pct": med_max}, force_proto

    def get_model_info(self) -> dict[str, Any]:
        thresholds, force_proto = self._ml_thresholds()
        return self.predictor.get_model_info(thresholds, force_prototype=force_proto)

    def list_predictions(
        self,
        page: int,
        per_page: int,
        location_id: int | None = None,
        risk_level: str | None = None,
        model_version: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        if start and end and start > end:
            raise ValidationError("start datetime must be <= end datetime.")
        thresholds, _ = self._ml_thresholds()
        items, total = self.predictions.list_predictions(
            page,
            per_page,
            location_id=location_id,
            risk_level=risk_level,
            model_version=model_version,
            start=start,
            end=end,
        )
        for row in items:
            pct = round(float(row.get("overflow_probability") or 0.0) * 100.0, 1)
            row["flood_probability_pct"] = pct
            row["risk_label"] = classify_probability_pct(
                pct, thresholds["low_max_pct"], thresholds["medium_max_pct"]
            )[0]
        return items, total

    def get_by_id(self, prediction_id: int) -> dict[str, Any]:
        record = self.predictions.get_by_id(prediction_id)
        if not record:
            raise NotFoundError(f"Prediction {prediction_id} not found.")
        thresholds, _ = self._ml_thresholds()
        pct = round(float(record.get("overflow_probability") or 0.0) * 100.0, 1)
        record["flood_probability_pct"] = pct
        record["risk_label"] = classify_probability_pct(
            pct, thresholds["low_max_pct"], thresholds["medium_max_pct"]
        )[0]
        return record

    def get_latest_per_location(self) -> list[dict[str, Any]]:
        thresholds, _ = self._ml_thresholds()
        rows = self.predictions.get_latest_per_location()
        for row in rows:
            pct = round(float(row.get("overflow_probability") or 0.0) * 100.0, 1)
            row["flood_probability_pct"] = pct
            row["risk_label"] = classify_probability_pct(
                pct, thresholds["low_max_pct"], thresholds["medium_max_pct"]
            )[0]
        return rows

    def predict_interactive(
        self,
        inputs: dict[str, Any],
        actor_id: int | None,
        req_meta: dict[str, str | None] | None = None,
        save: bool = False,
    ) -> dict[str, Any]:
        """Run interactive prediction from user-supplied parameters; optionally persist atomically."""
        location_id = int(inputs["location_id"])
        location = self.locations.get_by_id(location_id)
        if not location:
            raise NotFoundError(f"Location {location_id} not found.")

        hist_count = inputs.get("historical_flood_count")
        if hist_count is None:
            hist_count = self.predictions.get_historical_flood_count(location_id)

        thresholds, force_proto = self._ml_thresholds()
        enriched_inputs = {
            **inputs,
            "drainage_capacity_lps": float(location.get("drainage_capacity_lps") or 1000.0),
            "critical_water_level_cm": float(location.get("critical_water_level_cm") or 60.0),
            "historical_flood_count": int(hist_count),
        }
        result = self.predictor.predict(
            enriched_inputs,
            low_max_pct=thresholds["low_max_pct"],
            medium_max_pct=thresholds["medium_max_pct"],
            force_prototype=force_proto,
        )
        result["location"] = {
            "id": location["id"],
            "code": location["code"],
            "name": location["name"],
        }
        result["saved"] = False
        result["prediction_id"] = None

        if save:
            req_meta = req_meta or {}
            horizon = int(result["horizon_minutes"])
            predicted_for = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0) + timedelta(minutes=horizon)
            db_payload = {
                "location_id": location_id,
                "rainfall_data_id": None,
                "drainage_data_id": None,
                "horizon_minutes": horizon,
                "runoff_index": result["runoff_index"],
                "coupling_score": result["coupling_score"],
                "predicted_water_depth_cm": result["predicted_water_depth_cm"],
                "overflow_probability": result["overflow_probability"],
                "risk_level": result["risk_level"],
                "model_version": result["model_version"],
                "confidence_score": None if result["is_prototype"] else 0.85,
                "features_json": {
                    **result["features_json"],
                    "contributing_factors": result["contributing_factors"],
                    "risk_label": result["risk_label"],
                    "mode": result["mode"],
                    "is_prototype": result["is_prototype"],
                },
                "predicted_for": predicted_for,
            }
            with self.db.transaction() as cur:
                pred_id = self.predictions.create(db_payload, created_by=actor_id, cursor=cur)
                saved_pred = self.predictions.get_by_id(pred_id, cursor=cur) or {"id": pred_id, **db_payload}
                from services.alert_service import AlertService

                triggered = AlertService(self.db).evaluate_location_in_tx(
                    location,
                    cursor=cur,
                    prediction=saved_pred,
                )
                self.admin.log_action(
                    user_id=actor_id,
                    action="prediction.save",
                    entity_type="flood_prediction",
                    entity_id=pred_id,
                    details={
                        "location_id": location_id,
                        "risk_label": result["risk_label"],
                        "probability_pct": result["flood_probability_pct"],
                        "model_version": result["model_version"],
                        "is_prototype": result["is_prototype"],
                        "alerts_triggered": len(triggered),
                    },
                    ip_address=req_meta.get("ip_address"),
                    user_agent=req_meta.get("user_agent"),
                    cursor=cur,
                )
            result["saved"] = True
            result["prediction_id"] = pred_id
            result["alerts_triggered"] = len(triggered)

        return result

    def export_csv(self, location_id: int | None = None, risk_level: str | None = None) -> str:
        thresholds, _ = self._ml_thresholds()
        rows = self.predictions.list_for_export(location_id=location_id, risk_level=risk_level)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "id", "location_code", "location_name", "horizon_minutes",
            "flood_probability_pct", "risk_label", "db_risk_level",
            "predicted_water_depth_cm", "coupling_score", "model_version",
            "predicted_for", "created_at",
        ])
        for r in rows:
            pct = round(float(r.get("overflow_probability") or 0.0) * 100.0, 1)
            label = classify_probability_pct(pct, thresholds["low_max_pct"], thresholds["medium_max_pct"])[0]
            writer.writerow([
                _safe_csv_cell(r.get("id")),
                _safe_csv_cell(r.get("location_code")),
                _safe_csv_cell(r.get("location_name")),
                _safe_csv_cell(r.get("horizon_minutes")),
                _safe_csv_cell(pct),
                _safe_csv_cell(label),
                _safe_csv_cell(r.get("risk_level")),
                _safe_csv_cell(r.get("predicted_water_depth_cm")),
                _safe_csv_cell(r.get("coupling_score")),
                _safe_csv_cell(r.get("model_version")),
                _safe_csv_cell(r.get("predicted_for")),
                _safe_csv_cell(r.get("created_at")),
            ])
        return buf.getvalue()

    @staticmethod
    def compute_coupling_nowcast(
        location: dict[str, Any],
        rainfall: dict[str, Any] | None,
        drainage: dict[str, Any] | None,
        config: dict[str, str],
        horizon_minutes: int,
    ) -> dict[str, Any]:
        """Compute coupled rainfall-drainage flood risk metrics for automated batch nowcasts."""
        rain_weight = float(config.get("rainfall_weight", 0.55))
        drain_weight = float(config.get("drainage_weight", 0.45))
        weight_sum = rain_weight + drain_weight
        if weight_sum <= 0:
            rain_weight, drain_weight = 0.55, 0.45
        else:
            rain_weight /= weight_sum
            drain_weight /= weight_sum

        mod_thresh = float(config.get("alert_moderate_threshold", 0.40))
        high_thresh = float(config.get("alert_high_threshold", 0.65))
        crit_thresh = float(config.get("alert_critical_threshold", 0.82))
        model_version = config.get("active_model_version", "coupling-baseline-v1")

        impervious = float(location.get("impervious_ratio", 0.65))
        crit_level = max(1.0, float(location.get("critical_water_level_cm", 60.0)))
        elevation = float(location.get("elevation_m", 5.0))

        rain_rate = float(rainfall["rainfall_mm_hr"]) if rainfall else 0.0
        rain_3h = float(rainfall["rainfall_3h_mm"]) if rainfall else 0.0
        water_level = float(drainage["water_level_cm"]) if drainage else 0.0
        utilization = float(drainage["capacity_utilization_pct"]) if drainage else 0.0
        blockage = float(drainage["blockage_pct"]) if drainage else 0.0
        pump_status = str(drainage.get("pump_status", "auto")) if drainage else "unknown"

        effective_rain = rain_rate * (0.65 + 0.35 * impervious) + (rain_3h * 0.12)
        runoff_index = round(_clamp(effective_rain / 60.0, 0.0, 2.0), 4)
        rain_stress = _clamp(runoff_index)

        pump_penalty = 0.15 if pump_status == "fault" else 0.0
        drain_stress = _clamp(
            0.50 * (utilization / 100.0)
            + 0.30 * (blockage / 100.0)
            + 0.20 * (water_level / crit_level)
            + pump_penalty
        )

        elevation_factor = _clamp(1.05 - (elevation / 100.0), 0.85, 1.05)
        interaction_term = 0.20 * rain_stress * drain_stress
        coupling_score = round(
            _clamp((rain_weight * rain_stress + drain_weight * drain_stress + interaction_term) * elevation_factor),
            4,
        )

        horizon_scale = 0.85 + 0.15 * min(horizon_minutes / 60.0, 3.0)
        overflow_probability = round(_clamp(coupling_score * horizon_scale), 4)

        projected_rise_cm = effective_rain * 0.45 * (0.6 + 0.8 * drain_stress) * (horizon_minutes / 60.0)
        predicted_water_depth_cm = round(max(0.0, water_level + projected_rise_cm), 2)

        if overflow_probability >= crit_thresh or predicted_water_depth_cm >= crit_level:
            risk_level = "critical"
        elif overflow_probability >= high_thresh:
            risk_level = "high"
        elif overflow_probability >= mod_thresh:
            risk_level = "moderate"
        else:
            risk_level = "low"

        confidence = 0.40 + (0.30 if rainfall else 0.0) + (0.30 if drainage else 0.0)
        predicted_for = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0) + timedelta(
            minutes=horizon_minutes
        )

        return {
            "location_id": int(location["id"]),
            "rainfall_data_id": int(rainfall["id"]) if rainfall else None,
            "drainage_data_id": int(drainage["id"]) if drainage else None,
            "horizon_minutes": horizon_minutes,
            "runoff_index": runoff_index,
            "coupling_score": coupling_score,
            "predicted_water_depth_cm": predicted_water_depth_cm,
            "overflow_probability": overflow_probability,
            "risk_level": risk_level,
            "model_version": model_version,
            "confidence_score": round(confidence, 4),
            "features_json": {
                "rainfall_mm_hr": rain_rate,
                "rainfall_3h_mm": rain_3h,
                "impervious_ratio": impervious,
                "water_level_cm": water_level,
                "capacity_utilization_pct": utilization,
                "blockage_pct": blockage,
                "pump_status": pump_status,
                "rain_stress": round(rain_stress, 4),
                "drain_stress": round(drain_stress, 4),
            },
            "predicted_for": predicted_for,
        }

    def run_nowcast(
        self,
        horizon_minutes: int,
        actor_id: int | None,
        req_meta: dict[str, str | None],
        location_id: int | None = None,
    ) -> dict[str, Any]:
        if location_id is not None:
            loc = self.locations.get_by_id(location_id)
            if not loc:
                raise NotFoundError(f"Location {location_id} not found.")
            targets = [loc]
        else:
            targets = self.locations.list_active()

        if not targets:
            raise ValidationError("No active monitoring locations available for prediction.")

        created_predictions: list[dict[str, Any]] = []
        created_alerts: list[dict[str, Any]] = []
        now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)

        with self.db.transaction() as cur:
            config = self.admin.get_config_map(cursor=cur)
            from services.alert_service import AlertService

            alert_svc = AlertService(self.db)
            for loc in targets:
                rain = self.rainfall.get_latest_for_location(loc["id"], cursor=cur)
                drain = self.drainage.get_latest_for_location(loc["id"], cursor=cur)
                pred_payload = self.compute_coupling_nowcast(loc, rain, drain, config, horizon_minutes)
                pred_id = self.predictions.create(pred_payload, created_by=actor_id, cursor=cur)
                pred_row = self.predictions.get_by_id(pred_id, cursor=cur) or {"id": pred_id, **pred_payload}
                created_predictions.append(pred_row)

                created_alerts.extend(
                    alert_svc.evaluate_location_in_tx(
                        loc,
                        cursor=cur,
                        rainfall=rain,
                        drainage=drain,
                        prediction=pred_row,
                        cfg=config,
                    )
                )

            self.admin.log_action(
                user_id=actor_id,
                action="prediction.run",
                entity_type="flood_prediction",
                entity_id=location_id if location_id is not None else "all_active",
                details={
                    "horizon_minutes": horizon_minutes,
                    "predictions_created": len(created_predictions),
                    "alerts_triggered": len(created_alerts),
                },
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )

        return {
            "predictions": created_predictions,
            "alerts_triggered": created_alerts,
            "summary": {
                "horizon_minutes": horizon_minutes,
                "predictions_created": len(created_predictions),
                "alerts_triggered": len(created_alerts),
            },
        }
