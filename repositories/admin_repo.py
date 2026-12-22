"""Repository for admin_logs and system_config tables."""

from __future__ import annotations

import json
from typing import Any

from database.base_repository import BaseRepository


class AdminRepository(BaseRepository):
    def log_action(
        self,
        user_id: int | None,
        action: str,
        entity_type: str,
        entity_id: str | int | None = None,
        details: dict[str, Any] | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        status: str = "success",
        cursor: Any | None = None,
    ) -> int:
        return self.insert(
            """
            INSERT INTO admin_logs (
                user_id, action, entity_type, entity_id, details_json,
                ip_address, user_agent, status
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                user_id,
                action,
                entity_type,
                str(entity_id) if entity_id is not None else None,
                json.dumps(details) if details is not None else None,
                ip_address,
                user_agent,
                status,
            ),
            cursor=cursor,
        )

    def list_logs(
        self,
        page: int,
        per_page: int,
        action: str | None = None,
        entity_type: str | None = None,
        user_id: int | None = None,
        status: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        where: list[str] = []
        params: list[Any] = []
        if action:
            where.append("al.action = %s")
            params.append(action)
        if entity_type:
            where.append("al.entity_type = %s")
            params.append(entity_type)
        if user_id is not None:
            where.append("al.user_id = %s")
            params.append(user_id)
        if status:
            where.append("al.status = %s")
            params.append(status)
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        return self.paginate(
            f"SELECT COUNT(*) FROM admin_logs al {where_sql}",
            f"""
            SELECT al.id, al.user_id, u.username, al.action, al.entity_type, al.entity_id,
                   al.details_json, al.ip_address, al.user_agent, al.status, al.created_at
            FROM admin_logs al
            LEFT JOIN users u ON u.id = al.user_id
            {where_sql}
            ORDER BY al.created_at DESC, al.id DESC
            """,
            params,
            page,
            per_page,
        )

    def get_all_config(self, cursor: Any | None = None) -> list[dict[str, Any]]:
        return self.fetch_all(
            """
            SELECT config_key, config_value, value_type, description, updated_by, updated_at
            FROM system_config
            ORDER BY config_key ASC
            """,
            cursor=cursor,
        )

    def get_config_item(self, config_key: str, cursor: Any | None = None) -> dict[str, Any] | None:
        return self.fetch_one(
            """
            SELECT config_key, config_value, value_type, description, updated_by, updated_at
            FROM system_config
            WHERE config_key = %s
            """,
            (config_key,),
            cursor=cursor,
        )

    def get_config_map(self, cursor: Any | None = None) -> dict[str, str]:
        rows = self.get_all_config(cursor=cursor)
        return {row["config_key"]: row["config_value"] for row in rows}

    def update_config(
        self,
        config_key: str,
        config_value: str,
        updated_by: int | None,
        cursor: Any | None = None,
    ) -> int:
        return self.execute(
            """
            UPDATE system_config
            SET config_value = %s, updated_by = %s
            WHERE config_key = %s
            """,
            (config_value, updated_by, config_key),
            cursor=cursor,
        )

    def get_system_statistics(self) -> dict[str, Any]:
        return (
            self.fetch_one(
                """
                SELECT
                    (SELECT COUNT(*) FROM users) AS total_users,
                    (SELECT COUNT(*) FROM users WHERE is_active = 1) AS active_users,
                    (SELECT COUNT(*) FROM locations) AS total_locations,
                    (SELECT COUNT(*) FROM locations WHERE is_active = 1) AS active_locations,
                    (SELECT COUNT(*) FROM rainfall_data) AS rainfall_records,
                    (SELECT COUNT(*) FROM drainage_data) AS drainage_records,
                    (SELECT COUNT(*) FROM flood_predictions) AS flood_predictions,
                    (SELECT COUNT(*) FROM flood_alerts WHERE status IN ('active', 'acknowledged')) AS unresolved_alerts,
                    (SELECT COUNT(*) FROM flood_history) AS flood_history_records,
                    (SELECT COUNT(*) FROM admin_logs) AS audit_log_records
                """
            )
            or {}
        )

    def browse_table_records(
        self,
        table_name: str,
        page: int,
        per_page: int,
    ) -> tuple[list[dict[str, Any]], int, list[str]]:
        """Read-only allowlisted table browser (never exposes password_hash)."""
        table_specs: dict[str, tuple[str, list[str]]] = {
            "users": ("id, username, email, full_name, role, is_active, last_login_at, created_at", ["id", "username", "email", "full_name", "role", "is_active", "last_login_at", "created_at"]),
            "locations": ("id, code, name, district, latitude, longitude, drainage_capacity_lps, is_active", ["id", "code", "name", "district", "latitude", "longitude", "drainage_capacity_lps", "is_active"]),
            "rainfall_data": ("id, location_id, rainfall_mm_hr, rainfall_24h_mm, source, remarks, recorded_at", ["id", "location_id", "rainfall_mm_hr", "rainfall_24h_mm", "source", "remarks", "recorded_at"]),
            "drainage_data": ("id, location_id, water_level_cm, flow_rate_lps, capacity_utilization_pct, blockage_pct, blockage_status, recorded_at", ["id", "location_id", "water_level_cm", "flow_rate_lps", "capacity_utilization_pct", "blockage_pct", "blockage_status", "recorded_at"]),
            "flood_predictions": ("id, location_id, horizon_minutes, overflow_probability, risk_level, model_version, created_at", ["id", "location_id", "horizon_minutes", "overflow_probability", "risk_level", "model_version", "created_at"]),
            "flood_alerts": ("id, location_id, alert_type, severity, status, title, triggered_at", ["id", "location_id", "alert_type", "severity", "status", "title", "triggered_at"]),
            "flood_history": ("id, location_id, event_date, peak_rainfall_mm_hr, peak_water_depth_cm, severity", ["id", "location_id", "event_date", "peak_rainfall_mm_hr", "peak_water_depth_cm", "severity"]),
            "admin_logs": ("id, user_id, action, entity_type, entity_id, status, created_at", ["id", "user_id", "action", "entity_type", "entity_id", "status", "created_at"]),
        }
        if table_name not in table_specs:
            raise ValueError(f"Unsupported table: {table_name}")
        cols_sql, cols = table_specs[table_name]
        items, total = self.paginate(
            f"SELECT COUNT(*) FROM {table_name}",
            f"SELECT {cols_sql} FROM {table_name} ORDER BY id DESC",
            (),
            page,
            per_page,
        )
        return items, total, cols

    def get_location_summary_report(self) -> list[dict[str, Any]]:
        return self.fetch_all(
            """
            SELECT
                l.code, l.name, l.district, l.latitude, l.longitude, l.drainage_capacity_lps,
                (SELECT COUNT(*) FROM rainfall_data r WHERE r.location_id = l.id) AS rainfall_count,
                (SELECT COUNT(*) FROM drainage_data d WHERE d.location_id = l.id) AS drainage_count,
                (SELECT COUNT(*) FROM flood_predictions p WHERE p.location_id = l.id) AS prediction_count,
                (SELECT COUNT(*) FROM flood_alerts a WHERE a.location_id = l.id AND a.status IN ('active', 'acknowledged')) AS unresolved_alerts,
                (SELECT ROUND(p2.overflow_probability * 100, 1) FROM flood_predictions p2 WHERE p2.location_id = l.id ORDER BY p2.created_at DESC, p2.id DESC LIMIT 1) AS latest_prob_pct,
                CASE WHEN l.is_active = 1 THEN 'Active' ELSE 'Inactive' END AS status
            FROM locations l
            ORDER BY l.code ASC
            """
        )
