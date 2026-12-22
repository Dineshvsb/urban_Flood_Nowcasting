"""Dashboard aggregation service (KPIs, interactive chart series, activity feed, CSV export)."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Any

from database.connection import DatabaseManager
from ml.predictor import classify_probability_pct
from repositories.admin_repo import AdminRepository
from repositories.dashboard_repo import DashboardRepository
from repositories.location_repo import LocationRepository
from utils.exceptions import NotFoundError, ValidationError

RISK_PRIORITY = ("critical", "high", "moderate", "low")


def _safe_csv_cell(value: Any) -> Any:
    """Prevent Excel/Sheets CSV formula injection on string cells."""
    if value is None:
        return ""
    if isinstance(value, str) and value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{value}"
    return value


def _derive_highest_risk(risk_dist: dict[str, Any]) -> str:
    for level in RISK_PRIORITY:
        if int(risk_dist.get(f"{level}_count") or 0) > 0:
            return level
    return "unknown"


class DashboardService:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db
        self.dashboard = DashboardRepository(db)
        self.locations = LocationRepository(db)
        self.admin = AdminRepository(db)

    def _validate_filters(
        self,
        location_id: int | None,
        start: datetime | None,
        end: datetime | None,
    ) -> dict[str, Any] | None:
        if start and end and start > end:
            raise ValidationError("start datetime must be <= end datetime.")
        if location_id is not None:
            loc = self.locations.get_by_id(location_id)
            if not loc:
                raise NotFoundError(f"Location {location_id} not found.")
            return loc
        return None

    def get_summary(self) -> dict[str, Any]:
        return {
            "counts": self.dashboard.get_summary_counts(),
            "risk_distribution": self.dashboard.get_latest_risk_summary(),
            "telemetry": self.dashboard.get_recent_telemetry_averages(),
        }

    def get_map_snapshot(
        self,
        risk_filter: str | None = None,
        search: str | None = None,
    ) -> list[dict[str, Any]]:
        """Enrich DB locations with prediction risk classification, marker colour, and alerts (zero hardcoding)."""
        cfg = self.admin.get_config_map()
        low_max = int(float(cfg.get("ml_low_max_pct", 34)))
        med_max = int(float(cfg.get("ml_medium_max_pct", 69)))
        color_map = {"Low": "green", "Medium": "orange", "High": "red", "No prediction": "grey"}

        zones = self.dashboard.get_map_snapshot()
        all_alerts = self.dashboard.get_recent_alerts(limit=100)
        alerts_by_loc: dict[int, list[dict[str, Any]]] = {}
        for a in all_alerts:
            alerts_by_loc.setdefault(int(a["location_id"]), []).append(a)

        enriched: list[dict[str, Any]] = []
        for z in zones:
            prob = z.get("overflow_probability")
            if prob is None:
                risk_label = "No prediction"
                prob_pct = None
                risk_key = "none"
            else:
                prob_pct = round(float(prob) * 100.0, 1)
                risk_label, _ = classify_probability_pct(prob_pct, low_max, med_max)
                risk_key = risk_label.lower()

            row = {
                **z,
                "flood_probability_pct": prob_pct,
                "risk_label": risk_label,
                "risk_key": risk_key,
                "marker_color": color_map[risk_label],
                "latest_prediction_time": z.get("prediction_created_at") or z.get("predicted_for"),
                "related_alerts": alerts_by_loc.get(int(z["id"]), [])[:5],
            }

            if risk_filter and risk_key != risk_filter.lower():
                continue
            if search:
                needle = search.lower()
                hay = f"{z.get('name', '')} {z.get('code', '')} {z.get('district', '')}".lower()
                if needle not in hay:
                    continue
            enriched.append(row)
        return enriched

    def get_trends(
        self,
        hours: int,
        location_id: int | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> dict[str, Any]:
        self._validate_filters(location_id, start, end)
        return {
            "window_hours": hours,
            "location_id": location_id,
            "rainfall": self.dashboard.get_rainfall_trend(hours, location_id=location_id, start=start, end=end),
            "drainage": self.dashboard.get_drainage_trend(hours, location_id=location_id, start=start, end=end),
            "predictions": self.dashboard.get_prediction_trend(hours, location_id=location_id, start=start, end=end),
        }

    def get_interactive_dashboard(
        self,
        hours: int = 24,
        location_id: int | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        include_usernames: bool = False,
    ) -> dict[str, Any]:
        """Full DB-backed payload for GET /api/dashboard."""
        selected_loc = self._validate_filters(location_id, start, end)
        locations = self.dashboard.list_active_locations_brief()
        counts = self.dashboard.get_summary_counts()
        alert_counts = self.dashboard.get_unresolved_alert_counts(location_id=location_id)
        risk = self.dashboard.get_latest_risk_summary(location_id=location_id)
        telemetry = self.dashboard.get_recent_telemetry_averages(location_id=location_id)
        zones = self.dashboard.get_map_snapshot(location_id=location_id)
        recent_alerts = self.dashboard.get_recent_alerts(location_id=location_id, start=start, end=end, limit=8)
        raw_activity = self.dashboard.get_recent_activity(limit=10)

        activity = [
            {
                "id": item["id"],
                "action": item["action"],
                "entity_type": item["entity_type"],
                "entity_id": item["entity_id"],
                "status": item["status"],
                "actor": item["username"] if include_usernames else ("operator" if item.get("username") else "system"),
                "created_at": item["created_at"],
            }
            for item in raw_activity
        ]

        # Derive KPI values strictly from DB rows (never hardcoded placeholders).
        rain_vals = [float(z["rainfall_mm_hr"]) for z in zones if z.get("rainfall_mm_hr") is not None]
        drain_vals = [float(z["water_level_cm"]) for z in zones if z.get("water_level_cm") is not None]
        util_vals = [float(z["capacity_utilization_pct"]) for z in zones if z.get("capacity_utilization_pct") is not None]
        prob_vals = [float(z["overflow_probability"]) for z in zones if z.get("overflow_probability") is not None]

        current_rain = (
            round(sum(rain_vals) / len(rain_vals), 2)
            if rain_vals
            else float(telemetry.get("avg_rainfall_mm_hr_1h") or 0.0)
        )
        peak_rain = max(rain_vals) if rain_vals else float(telemetry.get("max_rainfall_mm_hr_1h") or 0.0)
        water_level = (
            round(sum(drain_vals) / len(drain_vals), 2)
            if drain_vals
            else float(telemetry.get("max_water_level_cm") or 0.0)
        )
        utilization = (
            round(sum(util_vals) / len(util_vals), 2)
            if util_vals
            else float(telemetry.get("avg_drainage_utilization_pct") or 0.0)
        )
        max_prob = max(prob_vals) if prob_vals else float(risk.get("max_overflow_probability") or 0.0)
        risk_level = _derive_highest_risk(risk)

        return {
            "filters": {
                "location_id": location_id,
                "location_name": selected_loc["name"] if selected_loc else "All Active Zones",
                "hours": hours,
                "start": start.isoformat() if start else None,
                "end": end.isoformat() if end else None,
            },
            "last_updated": datetime.now(timezone.utc).isoformat(),
            "locations": locations,
            "kpis": {
                "current_rainfall_mm_hr": current_rain,
                "peak_rainfall_mm_hr": round(peak_rain, 2),
                "drainage_water_level_cm": water_level,
                "drainage_utilization_pct": utilization,
                "flood_probability": round(max_prob, 4),
                "flood_risk_level": risk_level,
                "monitoring_locations": int(counts.get("active_locations") or len(locations)),
                "unresolved_alerts": int(alert_counts.get("unresolved_alerts") or 0),
                "emergency_alerts": int(alert_counts.get("emergency_alerts") or 0),
                "warning_alerts": int(alert_counts.get("warning_alerts") or 0),
                "has_rainfall_data": len(rain_vals) > 0,
                "has_drainage_data": len(drain_vals) > 0,
                "has_prediction_data": len(prob_vals) > 0,
            },
            "risk_distribution": {
                "critical": int(risk.get("critical_count") or 0),
                "high": int(risk.get("high_count") or 0),
                "moderate": int(risk.get("moderate_count") or 0),
                "low": int(risk.get("low_count") or 0),
            },
            "zones": zones,
            "recent_alerts": recent_alerts,
            "recent_activity": activity,
        }

    def get_chart_data(
        self,
        hours: int = 24,
        location_id: int | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> dict[str, Any]:
        """Full DB-backed time-series and distribution payload for GET /api/chart-data."""
        self._validate_filters(location_id, start, end)
        risk = self.dashboard.get_latest_risk_summary(location_id=location_id)
        prob_rows = self.dashboard.get_location_probabilities(location_id=location_id)

        return {
            "filters": {
                "location_id": location_id,
                "hours": hours,
                "start": start.isoformat() if start else None,
                "end": end.isoformat() if end else None,
            },
            "last_updated": datetime.now(timezone.utc).isoformat(),
            "rainfall_history": self.dashboard.get_rainfall_trend(
                hours, location_id=location_id, start=start, end=end
            ),
            "flood_risk_distribution": {
                "critical": int(risk.get("critical_count") or 0),
                "high": int(risk.get("high_count") or 0),
                "moderate": int(risk.get("moderate_count") or 0),
                "low": int(risk.get("low_count") or 0),
            },
            "drainage_water_levels": self.dashboard.get_drainage_trend(
                hours, location_id=location_id, start=start, end=end
            ),
            "location_probabilities": [
                {
                    "location_id": row["location_id"],
                    "code": row["code"],
                    "name": row["name"],
                    "overflow_probability": float(row["overflow_probability"]) if row.get("overflow_probability") is not None else 0.0,
                    "risk_level": row.get("risk_level") or "unknown",
                    "predicted_water_depth_cm": float(row["predicted_water_depth_cm"]) if row.get("predicted_water_depth_cm") is not None else None,
                    "coupling_score": float(row["coupling_score"]) if row.get("coupling_score") is not None else None,
                    "has_prediction": row.get("overflow_probability") is not None,
                }
                for row in prob_rows
            ],
        }

    def export_dashboard_csv(
        self,
        hours: int = 24,
        location_id: int | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> str:
        """Render filtered zone snapshot & chart trends into safe CSV text."""
        self._validate_filters(location_id, start, end)
        zones = self.dashboard.get_map_snapshot(location_id=location_id)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "zone_code",
            "zone_name",
            "district",
            "rainfall_mm_hr",
            "water_level_cm",
            "capacity_utilization_pct",
            "blockage_pct",
            "pump_status",
            "sensor_status",
            "overflow_probability",
            "risk_level",
            "predicted_water_depth_cm",
            "active_alert_count",
            "rainfall_recorded_at",
            "drainage_recorded_at",
        ])
        for z in zones:
            writer.writerow([
                _safe_csv_cell(z.get("code")),
                _safe_csv_cell(z.get("name")),
                _safe_csv_cell(z.get("district")),
                _safe_csv_cell(z.get("rainfall_mm_hr")),
                _safe_csv_cell(z.get("water_level_cm")),
                _safe_csv_cell(z.get("capacity_utilization_pct")),
                _safe_csv_cell(z.get("blockage_pct")),
                _safe_csv_cell(z.get("pump_status")),
                _safe_csv_cell(z.get("sensor_status")),
                _safe_csv_cell(z.get("overflow_probability")),
                _safe_csv_cell(z.get("risk_level")),
                _safe_csv_cell(z.get("predicted_water_depth_cm")),
                _safe_csv_cell(z.get("active_alert_count")),
                _safe_csv_cell(z.get("rainfall_recorded_at")),
                _safe_csv_cell(z.get("drainage_recorded_at")),
            ])
        return buf.getvalue()
