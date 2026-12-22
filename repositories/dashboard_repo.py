"""Repository for aggregated dashboard KPI, map snapshot, and trend queries."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from database.base_repository import BaseRepository


class DashboardRepository(BaseRepository):
    @staticmethod
    def _time_window_clause(
        column: str,
        hours: int,
        start: datetime | None,
        end: datetime | None,
        location_id: int | None,
    ) -> tuple[str, list[Any]]:
        where: list[str] = []
        params: list[Any] = []
        if start is not None:
            where.append(f"{column} >= %s")
            params.append(start)
        if end is not None:
            where.append(f"{column} <= %s")
            params.append(end)
        if start is None and end is None:
            where.append(f"{column} >= (UTC_TIMESTAMP() - INTERVAL %s HOUR)")
            params.append(hours)
        if location_id is not None:
            where.append("location_id = %s")
            params.append(location_id)
        return " AND ".join(where), params

    def list_active_locations_brief(self) -> list[dict[str, Any]]:
        return self.fetch_all(
            """
            SELECT id, code, name, district, warning_water_level_cm, critical_water_level_cm
            FROM locations
            WHERE is_active = 1
            ORDER BY code ASC, id ASC
            """
        )

    def get_summary_counts(self) -> dict[str, Any]:
        return (
            self.fetch_one(
                """
                SELECT
                    (SELECT COUNT(*) FROM locations WHERE is_active = 1) AS active_locations,
                    (SELECT COUNT(*) FROM flood_alerts WHERE status = 'active') AS active_alerts,
                    (SELECT COUNT(*) FROM flood_alerts WHERE status IN ('active', 'acknowledged')) AS unresolved_alerts,
                    (SELECT COUNT(*) FROM flood_alerts WHERE status = 'active' AND severity = 'emergency') AS emergency_alerts,
                    (SELECT COUNT(*) FROM flood_alerts WHERE status = 'active' AND severity = 'warning') AS warning_alerts,
                    (SELECT COUNT(*) FROM flood_alerts WHERE status = 'active' AND severity = 'watch') AS watch_alerts,
                    (SELECT COUNT(*) FROM flood_alerts WHERE status = 'active' AND severity = 'advisory') AS advisory_alerts,
                    (SELECT COUNT(*) FROM flood_history) AS historical_events,
                    (SELECT COUNT(*) FROM users WHERE is_active = 1) AS active_users
                """
            )
            or {}
        )

    def get_unresolved_alert_counts(self, location_id: int | None = None) -> dict[str, Any]:
        where = ["status IN ('active', 'acknowledged')"]
        params: list[Any] = []
        if location_id is not None:
            where.append("location_id = %s")
            params.append(location_id)
        return (
            self.fetch_one(
                f"""
                SELECT
                    COUNT(*) AS unresolved_alerts,
                    SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END) AS active_alerts,
                    SUM(CASE WHEN severity = 'emergency' THEN 1 ELSE 0 END) AS emergency_alerts,
                    SUM(CASE WHEN severity = 'warning' THEN 1 ELSE 0 END) AS warning_alerts
                FROM flood_alerts
                WHERE {' AND '.join(where)}
                """,
                params,
            )
            or {}
        )

    def get_latest_risk_summary(self, location_id: int | None = None) -> dict[str, Any]:
        where_clause = "AND location_id = %s" if location_id is not None else ""
        params: tuple[Any, ...] = (location_id,) if location_id is not None else ()
        return (
            self.fetch_one(
                f"""
                SELECT
                    COUNT(*) AS tracked_locations,
                    SUM(CASE WHEN risk_level = 'critical' THEN 1 ELSE 0 END) AS critical_count,
                    SUM(CASE WHEN risk_level = 'high' THEN 1 ELSE 0 END) AS high_count,
                    SUM(CASE WHEN risk_level = 'moderate' THEN 1 ELSE 0 END) AS moderate_count,
                    SUM(CASE WHEN risk_level = 'low' THEN 1 ELSE 0 END) AS low_count,
                    COALESCE(MAX(overflow_probability), 0) AS max_overflow_probability
                FROM (
                    SELECT location_id, risk_level, overflow_probability,
                           ROW_NUMBER() OVER (PARTITION BY location_id ORDER BY created_at DESC, id DESC) AS rn
                    FROM flood_predictions
                    WHERE 1=1 {where_clause}
                ) latest
                WHERE latest.rn = 1
                """,
                params,
            )
            or {}
        )

    def get_recent_telemetry_averages(self, location_id: int | None = None) -> dict[str, Any]:
        loc_sql = "AND location_id = %s" if location_id is not None else ""
        p_loc: tuple[Any, ...] = (location_id,) if location_id is not None else ()
        return (
            self.fetch_one(
                f"""
                SELECT
                    (SELECT COALESCE(AVG(rainfall_mm_hr), 0)
                     FROM rainfall_data
                     WHERE recorded_at >= (UTC_TIMESTAMP() - INTERVAL 1 HOUR) {loc_sql}) AS avg_rainfall_mm_hr_1h,
                    (SELECT COALESCE(MAX(rainfall_mm_hr), 0)
                     FROM rainfall_data
                     WHERE recorded_at >= (UTC_TIMESTAMP() - INTERVAL 1 HOUR) {loc_sql}) AS max_rainfall_mm_hr_1h,
                    (SELECT COALESCE(AVG(capacity_utilization_pct), 0)
                     FROM (
                         SELECT capacity_utilization_pct,
                                ROW_NUMBER() OVER (PARTITION BY location_id ORDER BY recorded_at DESC, id DESC) AS rn
                         FROM drainage_data
                         WHERE 1=1 {loc_sql}
                     ) d WHERE d.rn = 1) AS avg_drainage_utilization_pct,
                    (SELECT COALESCE(MAX(water_level_cm), 0)
                     FROM (
                         SELECT water_level_cm,
                                ROW_NUMBER() OVER (PARTITION BY location_id ORDER BY recorded_at DESC, id DESC) AS rn
                         FROM drainage_data
                         WHERE 1=1 {loc_sql}
                     ) d WHERE d.rn = 1) AS max_water_level_cm
                """,
                p_loc * 4,
            )
            or {}
        )

    def get_map_snapshot(self, location_id: int | None = None) -> list[dict[str, Any]]:
        loc_filter = "AND l.id = %s" if location_id is not None else ""
        params: tuple[Any, ...] = (location_id,) if location_id is not None else ()
        return self.fetch_all(
            f"""
            SELECT
                l.id, l.code, l.name, l.district, l.latitude, l.longitude,
                l.elevation_m, l.impervious_ratio, l.drainage_capacity_lps,
                l.warning_water_level_cm, l.critical_water_level_cm, l.population_exposed,
                r.rainfall_mm_hr, r.rainfall_1h_mm, r.recorded_at AS rainfall_recorded_at,
                d.water_level_cm, d.flow_rate_lps, d.capacity_utilization_pct,
                d.blockage_pct, d.pump_status, d.sensor_status, d.recorded_at AS drainage_recorded_at,
                w.temperature_c, w.humidity_pct, w.condition_text, w.observed_at AS weather_observed_at,
                p.id AS latest_prediction_id, p.coupling_score, p.predicted_water_depth_cm,
                p.overflow_probability, p.risk_level, p.model_version, p.predicted_for,
                p.created_at AS prediction_created_at,
                COALESCE(al.active_alert_count, 0) AS active_alert_count
            FROM locations l
            LEFT JOIN (
                SELECT location_id, rainfall_mm_hr, rainfall_1h_mm, recorded_at,
                       ROW_NUMBER() OVER (PARTITION BY location_id ORDER BY recorded_at DESC, id DESC) AS rn
                FROM rainfall_data
            ) r ON r.location_id = l.id AND r.rn = 1
            LEFT JOIN (
                SELECT location_id, water_level_cm, flow_rate_lps, capacity_utilization_pct,
                       blockage_pct, pump_status, sensor_status, recorded_at,
                       ROW_NUMBER() OVER (PARTITION BY location_id ORDER BY recorded_at DESC, id DESC) AS rn
                FROM drainage_data
            ) d ON d.location_id = l.id AND d.rn = 1
            LEFT JOIN (
                SELECT location_id, temperature_c, humidity_pct, condition_text, observed_at,
                       ROW_NUMBER() OVER (PARTITION BY location_id ORDER BY observed_at DESC, id DESC) AS rn
                FROM weather_observations
            ) w ON w.location_id = l.id AND w.rn = 1
            LEFT JOIN (
                SELECT id, location_id, coupling_score, predicted_water_depth_cm,
                       overflow_probability, risk_level, model_version, predicted_for, created_at,
                       ROW_NUMBER() OVER (PARTITION BY location_id ORDER BY created_at DESC, id DESC) AS rn
                FROM flood_predictions
            ) p ON p.location_id = l.id AND p.rn = 1
            LEFT JOIN (
                SELECT location_id, COUNT(*) AS active_alert_count
                FROM flood_alerts
                WHERE status IN ('active', 'acknowledged')
                GROUP BY location_id
            ) al ON al.location_id = l.id
            WHERE l.is_active = 1 {loc_filter}
            ORDER BY COALESCE(p.overflow_probability, 0) DESC, l.code ASC
            """,
            params,
        )

    def get_recent_alerts(
        self,
        location_id: int | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        where: list[str] = ["a.status IN ('active', 'acknowledged')"]
        params: list[Any] = []
        if location_id is not None:
            where.append("a.location_id = %s")
            params.append(location_id)
        if start is not None:
            where.append("a.triggered_at >= %s")
            params.append(start)
        if end is not None:
            where.append("a.triggered_at <= %s")
            params.append(end)
        params.append(limit)
        return self.fetch_all(
            f"""
            SELECT a.id, a.location_id, l.code AS location_code, l.name AS location_name,
                   a.prediction_id, a.severity, a.title, a.message, a.status, a.triggered_at
            FROM flood_alerts a
            JOIN locations l ON l.id = a.location_id
            WHERE {' AND '.join(where)}
            ORDER BY FIELD(a.severity, 'emergency', 'warning', 'watch', 'advisory'),
                     a.triggered_at DESC, a.id DESC
            LIMIT %s
            """,
            params,
        )

    def get_recent_activity(self, limit: int = 10) -> list[dict[str, Any]]:
        return self.fetch_all(
            """
            SELECT al.id, al.action, al.entity_type, al.entity_id,
                   al.status, al.created_at, u.username
            FROM admin_logs al
            LEFT JOIN users u ON u.id = al.user_id
            ORDER BY al.created_at DESC, al.id DESC
            LIMIT %s
            """,
            (limit,),
        )

    def get_rainfall_trend(
        self,
        hours: int,
        location_id: int | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[dict[str, Any]]:
        where_sql, params = self._time_window_clause("recorded_at", hours, start, end, location_id)
        return self.fetch_all(
            f"""
            SELECT CONCAT(DATE(recorded_at), ' ', LPAD(HOUR(recorded_at), 2, '0'), ':00:00') AS bucket_hour,
                   AVG(rainfall_mm_hr) AS avg_rainfall_mm_hr,
                   MAX(rainfall_mm_hr) AS max_rainfall_mm_hr,
                   COUNT(*) AS samples
            FROM rainfall_data
            WHERE {where_sql}
            GROUP BY bucket_hour
            ORDER BY bucket_hour ASC
            """,
            params,
        )

    def get_drainage_trend(
        self,
        hours: int,
        location_id: int | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[dict[str, Any]]:
        where_sql, params = self._time_window_clause("recorded_at", hours, start, end, location_id)
        return self.fetch_all(
            f"""
            SELECT CONCAT(DATE(recorded_at), ' ', LPAD(HOUR(recorded_at), 2, '0'), ':00:00') AS bucket_hour,
                   AVG(water_level_cm) AS avg_water_level_cm,
                   MAX(water_level_cm) AS max_water_level_cm,
                   AVG(capacity_utilization_pct) AS avg_utilization_pct,
                   MAX(blockage_pct) AS max_blockage_pct
            FROM drainage_data
            WHERE {where_sql}
            GROUP BY bucket_hour
            ORDER BY bucket_hour ASC
            """,
            params,
        )

    def get_prediction_trend(
        self,
        hours: int,
        location_id: int | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[dict[str, Any]]:
        where_sql, params = self._time_window_clause("created_at", hours, start, end, location_id)
        return self.fetch_all(
            f"""
            SELECT CONCAT(DATE(created_at), ' ', LPAD(HOUR(created_at), 2, '0'), ':00:00') AS bucket_hour,
                   AVG(overflow_probability) AS avg_overflow_probability,
                   MAX(overflow_probability) AS max_overflow_probability,
                   AVG(coupling_score) AS avg_coupling_score
            FROM flood_predictions
            WHERE {where_sql}
            GROUP BY bucket_hour
            ORDER BY bucket_hour ASC
            """,
            params,
        )

    def get_location_probabilities(self, location_id: int | None = None) -> list[dict[str, Any]]:
        loc_filter = "AND l.id = %s" if location_id is not None else ""
        params: tuple[Any, ...] = (location_id,) if location_id is not None else ()
        return self.fetch_all(
            f"""
            SELECT l.id AS location_id, l.code, l.name,
                   p.overflow_probability, p.risk_level, p.predicted_water_depth_cm,
                   p.coupling_score, p.predicted_for
            FROM locations l
            LEFT JOIN (
                SELECT location_id, overflow_probability, risk_level, predicted_water_depth_cm,
                       coupling_score, predicted_for,
                       ROW_NUMBER() OVER (PARTITION BY location_id ORDER BY created_at DESC, id DESC) AS rn
                FROM flood_predictions
            ) p ON p.location_id = l.id AND p.rn = 1
            WHERE l.is_active = 1 {loc_filter}
            ORDER BY COALESCE(p.overflow_probability, 0) DESC, l.code ASC
            """,
            params,
        )
