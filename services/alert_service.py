"""Flood alert lifecycle, deduplicated automated evaluation, notifications, and CSV export."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Any

from database.connection import DatabaseManager
from repositories.admin_repo import AdminRepository
from repositories.alert_repo import AlertRepository
from repositories.drainage_repo import DrainageRepository
from repositories.location_repo import LocationRepository
from repositories.prediction_repo import PredictionRepository
from repositories.rainfall_repo import RainfallRepository
from services.dashboard_service import _safe_csv_cell
from utils.exceptions import ConflictError, NotFoundError

ALERT_TYPE_LABELS = {
    "high_flood_probability": "High flood probability",
    "medium_flood_risk": "Medium flood risk",
    "drainage_blockage": "Drainage blockage",
    "critical_water_level": "Critical water level",
    "abnormal_drainage_flow": "Abnormal drainage flow",
}


class AlertService:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db
        self.alerts = AlertRepository(db)
        self.locations = LocationRepository(db)
        self.rainfall = RainfallRepository(db)
        self.drainage = DrainageRepository(db)
        self.predictions = PredictionRepository(db)
        self.admin = AdminRepository(db)

    @staticmethod
    def _decorate(row: dict[str, Any]) -> dict[str, Any]:
        atype = str(row.get("alert_type") or "high_flood_probability")
        return {**row, "alert_type_label": ALERT_TYPE_LABELS.get(atype, atype)}

    def list_alerts(
        self,
        page: int,
        per_page: int,
        status: str | None = None,
        severity: str | None = None,
        alert_type: str | None = None,
        location_id: int | None = None,
        search: str | None = None,
        sort_by: str = "triggered_at",
        sort_dir: str = "desc",
    ) -> tuple[list[dict[str, Any]], int]:
        items, total = self.alerts.list_alerts(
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
        return [self._decorate(r) for r in items], total

    def list_active(self) -> list[dict[str, Any]]:
        return [self._decorate(r) for r in self.alerts.list_active()]

    def get_alert_detail(self, alert_id: int) -> dict[str, Any]:
        alert = self.alerts.get_by_id(alert_id)
        if not alert:
            raise NotFoundError(f"Alert {alert_id} not found.")
        loc_id = int(alert["location_id"])
        related_rain = (
            self.rainfall.get_by_id(int(alert["rainfall_data_id"]))
            if alert.get("rainfall_data_id")
            else self.rainfall.get_latest_for_location(loc_id)
        )
        related_drain = (
            self.drainage.get_by_id(int(alert["drainage_data_id"]))
            if alert.get("drainage_data_id")
            else self.drainage.get_latest_for_location(loc_id)
        )
        related_pred = (
            self.predictions.get_by_id(int(alert["prediction_id"]))
            if alert.get("prediction_id")
            else self.predictions.get_latest_for_location(loc_id)
        )
        return {
            **self._decorate(alert),
            "related_rainfall": related_rain,
            "related_drainage": related_drain,
            "related_prediction": related_pred,
            "notifications": self.alerts.get_notifications(alert_id),
        }

    def create_alert(
        self,
        payload: dict[str, Any],
        actor_id: int | None,
        req_meta: dict[str, str | None],
    ) -> dict[str, Any]:
        if not self.locations.get_by_id(payload["location_id"]):
            raise NotFoundError(f"Location {payload['location_id']} not found.")
        if payload.get("prediction_id") is not None:
            if not self.predictions.get_by_id(payload["prediction_id"]):
                raise NotFoundError(f"Prediction {payload['prediction_id']} not found.")

        payload = {
            **payload,
            "alert_type": payload.get("alert_type") or "high_flood_probability",
            "status": "active",
            "triggered_at": payload.get("triggered_at") or datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0),
        }
        with self.db.transaction() as cur:
            alert_id = self.alerts.create(payload, cursor=cur)
            self.alerts.create_notification(
                alert_id=alert_id,
                channel=payload.get("channel", "dashboard"),
                delivery_status="sent",
                cursor=cur,
            )
            self.admin.log_action(
                user_id=actor_id,
                action="alert.create",
                entity_type="flood_alert",
                entity_id=alert_id,
                details={"severity": payload["severity"], "alert_type": payload["alert_type"], "location_id": payload["location_id"]},
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
            created = self.alerts.get_by_id(alert_id, cursor=cur)
        return self._decorate(created or {"id": alert_id})

    @staticmethod
    def _build_candidates(
        location: dict[str, Any],
        rainfall: dict[str, Any] | None,
        drainage: dict[str, Any] | None,
        prediction: dict[str, Any] | None,
        cfg: dict[str, str],
    ) -> list[dict[str, Any]]:
        """Evaluate real telemetry & prediction rows to determine non-fake alert triggers."""
        candidates: list[dict[str, Any]] = []
        low_max = float(cfg.get("ml_low_max_pct", 34))
        med_max = float(cfg.get("ml_medium_max_pct", 69))
        blocked_pct = float(cfg.get("drainage_blocked_pct", 70.0))
        warn_block_pct = float(cfg.get("drainage_warning_blockage_pct", 30.0))
        flow_low_pct = float(cfg.get("drainage_abnormal_flow_low_pct", 5.0))
        flow_high_pct = float(cfg.get("drainage_abnormal_flow_high_pct", 110.0))
        crit_water = float(location.get("critical_water_level_cm") or 60.0)

        loc_name = location.get("name") or location.get("code")
        loc_code = location.get("code") or f"LOC-{location['id']}"
        rain_id = rainfall["id"] if rainfall else None
        drain_id = drainage["id"] if drainage else None
        pred_id = prediction["id"] if prediction else None

        # 1 & 2. Flood probability risk alerts from actual saved predictions
        if prediction and prediction.get("overflow_probability") is not None:
            prob_pct = round(float(prediction["overflow_probability"]) * 100.0, 1)
            if prob_pct > med_max:
                candidates.append({
                    "alert_type": "high_flood_probability",
                    "severity": "emergency",
                    "title": f"High Flood Probability: {loc_name}",
                    "message": f"Latest prediction indicates {prob_pct:.1f}% flood probability at {loc_code}.",
                    "trigger_reason": f"Predicted overflow probability {prob_pct:.1f}% exceeded High threshold (>{med_max:.0f}%).",
                    "prediction_id": pred_id, "rainfall_data_id": rain_id, "drainage_data_id": drain_id,
                })
            elif prob_pct > low_max:
                candidates.append({
                    "alert_type": "medium_flood_risk",
                    "severity": "watch",
                    "title": f"Medium Flood Risk: {loc_name}",
                    "message": f"Latest prediction indicates {prob_pct:.1f}% flood probability at {loc_code}.",
                    "trigger_reason": f"Predicted overflow probability {prob_pct:.1f}% is within Medium band ({low_max + 1:.0f}-{med_max:.0f}%).",
                    "prediction_id": pred_id, "rainfall_data_id": rain_id, "drainage_data_id": drain_id,
                })

        # 3, 4 & 5. Real drainage condition alerts
        if drainage:
            water = float(drainage.get("water_level_cm") or 0.0)
            util = float(drainage.get("capacity_utilization_pct") or 0.0)
            block_pct = float(drainage.get("blockage_pct") or 0.0)
            block_status = str(drainage.get("blockage_status") or "clear").lower()
            rain_rate = float(rainfall.get("rainfall_mm_hr") or 0.0) if rainfall else 0.0

            if block_status == "blocked" or block_pct >= blocked_pct:
                candidates.append({
                    "alert_type": "drainage_blockage",
                    "severity": "emergency",
                    "title": f"Severe Drainage Blockage: {loc_name}",
                    "message": f"Blockage at {block_pct:.0f}% ({block_status}) restricts stormwater flow at {loc_code}.",
                    "trigger_reason": f"Blockage {block_pct:.0f}% / status '{block_status}' reached threshold (>={blocked_pct:.0f}%).",
                    "prediction_id": pred_id, "rainfall_data_id": rain_id, "drainage_data_id": drain_id,
                })
            elif block_status == "partial" or block_pct >= warn_block_pct:
                candidates.append({
                    "alert_type": "drainage_blockage",
                    "severity": "warning",
                    "title": f"Partial Drainage Blockage: {loc_name}",
                    "message": f"Partial blockage ({block_pct:.0f}%) detected at {loc_code}.",
                    "trigger_reason": f"Blockage {block_pct:.0f}% / status '{block_status}' reached warning threshold (>={warn_block_pct:.0f}%).",
                    "prediction_id": pred_id, "rainfall_data_id": rain_id, "drainage_data_id": drain_id,
                })

            if water >= crit_water:
                candidates.append({
                    "alert_type": "critical_water_level",
                    "severity": "emergency",
                    "title": f"Critical Water Level: {loc_name}",
                    "message": f"Drainage depth reached {water:.1f} cm (critical threshold {crit_water:.1f} cm) at {loc_code}.",
                    "trigger_reason": f"Measured water level {water:.1f} cm >= critical threshold {crit_water:.1f} cm.",
                    "prediction_id": pred_id, "rainfall_data_id": rain_id, "drainage_data_id": drain_id,
                })

            if util >= flow_high_pct:
                candidates.append({
                    "alert_type": "abnormal_drainage_flow",
                    "severity": "warning",
                    "title": f"Abnormal Drainage Flow Surge: {loc_name}",
                    "message": f"Flow load at {util:.1f}% exceeds design capacity at {loc_code}.",
                    "trigger_reason": f"Flow utilization {util:.1f}% >= surge limit {flow_high_pct:.1f}%.",
                    "prediction_id": pred_id, "rainfall_data_id": rain_id, "drainage_data_id": drain_id,
                })
            elif rain_rate >= 20.0 and util <= flow_low_pct:
                candidates.append({
                    "alert_type": "abnormal_drainage_flow",
                    "severity": "warning",
                    "title": f"Abnormal Low Flow During Heavy Rain: {loc_name}",
                    "message": f"Only {util:.1f}% flow utilization despite {rain_rate:.1f} mm/h rainfall at {loc_code}.",
                    "trigger_reason": f"Potential choke: rainfall {rain_rate:.1f} mm/h with flow utilization {util:.1f}% <= {flow_low_pct:.1f}%.",
                    "prediction_id": pred_id, "rainfall_data_id": rain_id, "drainage_data_id": drain_id,
                })

        return candidates

    def evaluate_location_in_tx(
        self,
        location: dict[str, Any],
        cursor: Any,
        rainfall: dict[str, Any] | None = None,
        drainage: dict[str, Any] | None = None,
        prediction: dict[str, Any] | None = None,
        cfg: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        """Create deduplicated alerts + unread dashboard notifications inside an active transaction."""
        config = cfg if cfg is not None else self.admin.get_config_map(cursor=cursor)
        rain = rainfall if rainfall is not None else self.rainfall.get_latest_for_location(location["id"], cursor=cursor)
        drain = drainage if drainage is not None else self.drainage.get_latest_for_location(location["id"], cursor=cursor)
        pred = prediction if prediction is not None else self.predictions.get_latest_for_location(location["id"], cursor=cursor)

        candidates = self._build_candidates(location, rain, drain, pred, config)
        created: list[dict[str, Any]] = []
        now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)

        for cand in candidates:
            existing = self.alerts.find_unresolved_by_type(int(location["id"]), cand["alert_type"], cursor=cursor)
            if existing:
                continue  # Deduplicate: never spam repeated unresolved alerts for the same condition.
            payload = {
                "location_id": int(location["id"]),
                **cand,
                "status": "active",
                "triggered_at": now,
            }
            alert_id = self.alerts.create(payload, cursor=cursor)
            self.alerts.create_notification(alert_id=alert_id, channel="dashboard", delivery_status="sent", cursor=cursor)
            row = self.alerts.get_by_id(alert_id, cursor=cursor) or {"id": alert_id, **payload}
            created.append(self._decorate(row))
        return created

    def evaluate_all_conditions(
        self,
        actor_id: int | None,
        req_meta: dict[str, str | None],
        location_id: int | None = None,
    ) -> dict[str, Any]:
        """Inspect actual database rows across active locations and trigger deduplicated alerts."""
        if location_id is not None:
            loc = self.locations.get_by_id(location_id)
            if not loc:
                raise NotFoundError(f"Location {location_id} not found.")
            targets = [loc]
        else:
            targets = self.locations.list_active()

        created_alerts: list[dict[str, Any]] = []
        with self.db.transaction() as cur:
            cfg = self.admin.get_config_map(cursor=cur)
            for loc in targets:
                created_alerts.extend(self.evaluate_location_in_tx(loc, cursor=cur, cfg=cfg))
            self.admin.log_action(
                user_id=actor_id,
                action="alert.evaluate",
                entity_type="flood_alert",
                entity_id=location_id if location_id is not None else "all_active",
                details={"locations_checked": len(targets), "alerts_created": len(created_alerts)},
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
        return {
            "locations_checked": len(targets),
            "alerts_created": len(created_alerts),
            "alerts": created_alerts,
        }

    def acknowledge_alert(
        self,
        alert_id: int,
        actor_id: int,
        req_meta: dict[str, str | None],
    ) -> dict[str, Any]:
        existing = self.alerts.get_by_id(alert_id)
        if not existing:
            raise NotFoundError(f"Alert {alert_id} not found.")
        if existing["status"] != "active":
            raise ConflictError(f"Alert {alert_id} cannot be acknowledged from status '{existing['status']}'.")
        with self.db.transaction() as cur:
            if self.alerts.acknowledge(alert_id, actor_id, cursor=cur) == 0:
                raise ConflictError(f"Alert {alert_id} status changed concurrently.")
            self.admin.log_action(
                user_id=actor_id,
                action="alert.acknowledge",
                entity_type="flood_alert",
                entity_id=alert_id,
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
            updated = self.alerts.get_by_id(alert_id, cursor=cur)
        return self._decorate(updated or existing)

    def resolve_alert(
        self,
        alert_id: int,
        actor_id: int,
        resolution_note: str | None,
        req_meta: dict[str, str | None],
    ) -> dict[str, Any]:
        existing = self.alerts.get_by_id(alert_id)
        if not existing:
            raise NotFoundError(f"Alert {alert_id} not found.")
        if existing["status"] not in {"active", "acknowledged"}:
            raise ConflictError(f"Alert {alert_id} cannot be resolved from status '{existing['status']}'.")
        with self.db.transaction() as cur:
            if self.alerts.resolve(alert_id, actor_id, resolution_note, cursor=cur) == 0:
                raise ConflictError(f"Alert {alert_id} status changed concurrently.")
            self.admin.log_action(
                user_id=actor_id,
                action="alert.resolve",
                entity_type="flood_alert",
                entity_id=alert_id,
                details={"note": resolution_note},
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
            updated = self.alerts.get_by_id(alert_id, cursor=cur)
        return self._decorate(updated or existing)

    def dismiss_alert(
        self,
        alert_id: int,
        actor_id: int,
        resolution_note: str | None,
        req_meta: dict[str, str | None],
    ) -> dict[str, Any]:
        existing = self.alerts.get_by_id(alert_id)
        if not existing:
            raise NotFoundError(f"Alert {alert_id} not found.")
        if existing["status"] not in {"active", "acknowledged"}:
            raise ConflictError(f"Alert {alert_id} cannot be dismissed from status '{existing['status']}'.")
        with self.db.transaction() as cur:
            if self.alerts.dismiss(alert_id, actor_id, resolution_note, cursor=cur) == 0:
                raise ConflictError(f"Alert {alert_id} status changed concurrently.")
            self.admin.log_action(
                user_id=actor_id,
                action="alert.dismiss",
                entity_type="flood_alert",
                entity_id=alert_id,
                details={"note": resolution_note},
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
            updated = self.alerts.get_by_id(alert_id, cursor=cur)
        return self._decorate(updated or existing)

    def get_notifications_feed(self, limit: int = 20) -> dict[str, Any]:
        items = self.alerts.list_notifications_feed(limit=limit)
        unread = self.alerts.count_unread_notifications()
        return {"unread_count": unread, "items": items}

    def mark_notification_read(self, notification_id: int) -> dict[str, Any]:
        with self.db.transaction() as cur:
            self.alerts.mark_notification_read(notification_id, cursor=cur)
        return {"id": notification_id, "is_read": True, "unread_count": self.alerts.count_unread_notifications()}

    def mark_all_notifications_read(self) -> dict[str, Any]:
        with self.db.transaction() as cur:
            updated = self.alerts.mark_all_notifications_read(cursor=cur)
        return {"marked_read": updated, "unread_count": 0}

    def export_csv(
        self,
        status: str | None = None,
        severity: str | None = None,
        alert_type: str | None = None,
        location_id: int | None = None,
        search: str | None = None,
    ) -> str:
        rows = self.alerts.list_for_export(status, severity, alert_type, location_id, search)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "id", "location_code", "location_name", "alert_type", "severity",
            "status", "title", "trigger_reason", "triggered_at",
            "acknowledged_at", "resolved_at", "resolution_note",
        ])
        for r in rows:
            writer.writerow([
                _safe_csv_cell(r.get("id")),
                _safe_csv_cell(r.get("location_code")),
                _safe_csv_cell(r.get("location_name")),
                _safe_csv_cell(r.get("alert_type")),
                _safe_csv_cell(r.get("severity")),
                _safe_csv_cell(r.get("status")),
                _safe_csv_cell(r.get("title")),
                _safe_csv_cell(r.get("trigger_reason")),
                _safe_csv_cell(r.get("triggered_at")),
                _safe_csv_cell(r.get("acknowledged_at")),
                _safe_csv_cell(r.get("resolved_at")),
                _safe_csv_cell(r.get("resolution_note")),
            ])
        return buf.getvalue()
