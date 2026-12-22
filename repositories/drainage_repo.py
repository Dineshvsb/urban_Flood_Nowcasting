"""Repository for the drainage_data table."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Sequence

from database.base_repository import BaseRepository

DRAINAGE_SELECT = """
    d.id, d.location_id, l.code AS location_code, l.name AS location_name,
    l.drainage_capacity_lps, l.warning_water_level_cm, l.critical_water_level_cm,
    d.water_level_cm, d.flow_rate_lps, d.capacity_utilization_pct, d.blockage_pct,
    d.blockage_status, d.pump_status, d.sensor_status, d.remarks,
    d.recorded_at, d.created_by, d.created_at
"""

DRAINAGE_SORT_MAP = {
    "recorded_at": "d.recorded_at",
    "water_level_cm": "d.water_level_cm",
    "flow_rate_lps": "d.flow_rate_lps",
    "capacity_utilization_pct": "d.capacity_utilization_pct",
    "blockage_pct": "d.blockage_pct",
    "location_code": "l.code",
}


class DrainageRepository(BaseRepository):
    @staticmethod
    def _build_filters(
        location_id: int | None = None,
        sensor_status: str | None = None,
        pump_status: str | None = None,
        blockage_status: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        search: str | None = None,
    ) -> tuple[str, list[Any]]:
        where: list[str] = []
        params: list[Any] = []
        if location_id is not None:
            where.append("d.location_id = %s")
            params.append(location_id)
        if sensor_status:
            where.append("d.sensor_status = %s")
            params.append(sensor_status)
        if pump_status:
            where.append("d.pump_status = %s")
            params.append(pump_status)
        if blockage_status:
            where.append("d.blockage_status = %s")
            params.append(blockage_status)
        if start:
            where.append("d.recorded_at >= %s")
            params.append(start)
        if end:
            where.append("d.recorded_at <= %s")
            params.append(end)
        if search:
            like = f"%{search}%"
            where.append("(l.code LIKE %s OR l.name LIKE %s OR COALESCE(d.remarks, '') LIKE %s OR d.blockage_status LIKE %s)")
            params.extend([like, like, like, like])
        return (f"WHERE {' AND '.join(where)}" if where else ""), params

    def get_by_id(self, record_id: int, cursor: Any | None = None) -> dict[str, Any] | None:
        return self.fetch_one(
            f"SELECT {DRAINAGE_SELECT} FROM drainage_data d "
            "JOIN locations l ON l.id = d.location_id WHERE d.id = %s",
            (record_id,),
            cursor=cursor,
        )

    def get_latest_for_location(self, location_id: int, cursor: Any | None = None) -> dict[str, Any] | None:
        return self.fetch_one(
            f"SELECT {DRAINAGE_SELECT} FROM drainage_data d "
            "JOIN locations l ON l.id = d.location_id "
            "WHERE d.location_id = %s ORDER BY d.recorded_at DESC, d.id DESC LIMIT 1",
            (location_id,),
            cursor=cursor,
        )

    def get_latest_per_location(self) -> list[dict[str, Any]]:
        return self.fetch_all(
            """
            SELECT * FROM (
                SELECT d.id, d.location_id, l.code AS location_code, l.name AS location_name,
                       l.warning_water_level_cm, l.critical_water_level_cm, l.drainage_capacity_lps,
                       d.water_level_cm, d.flow_rate_lps, d.capacity_utilization_pct,
                       d.blockage_pct, d.blockage_status, d.pump_status, d.sensor_status,
                       d.remarks, d.recorded_at, d.created_at,
                       ROW_NUMBER() OVER (PARTITION BY d.location_id ORDER BY d.recorded_at DESC, d.id DESC) AS rn
                FROM drainage_data d
                JOIN locations l ON l.id = d.location_id
                WHERE l.is_active = 1
            ) ranked
            WHERE ranked.rn = 1
            ORDER BY ranked.location_code ASC
            """
        )

    def get_critical_locations(self, utilization_threshold: float, blockage_threshold: float) -> list[dict[str, Any]]:
        return self.fetch_all(
            """
            SELECT * FROM (
                SELECT d.id, d.location_id, l.code AS location_code, l.name AS location_name,
                       l.warning_water_level_cm, l.critical_water_level_cm, l.drainage_capacity_lps,
                       d.water_level_cm, d.flow_rate_lps, d.capacity_utilization_pct,
                       d.blockage_pct, d.blockage_status, d.pump_status, d.sensor_status,
                       d.remarks, d.recorded_at,
                       ROW_NUMBER() OVER (PARTITION BY d.location_id ORDER BY d.recorded_at DESC, d.id DESC) AS rn
                FROM drainage_data d
                JOIN locations l ON l.id = d.location_id
                WHERE l.is_active = 1
            ) ranked
            WHERE ranked.rn = 1
              AND (
                  ranked.capacity_utilization_pct >= %s
                  OR ranked.blockage_pct >= %s
                  OR ranked.blockage_status = 'blocked'
                  OR ranked.water_level_cm >= ranked.warning_water_level_cm
                  OR ranked.pump_status = 'fault'
                  OR ranked.sensor_status = 'offline'
              )
            ORDER BY ranked.capacity_utilization_pct DESC, ranked.water_level_cm DESC
            """,
            (utilization_threshold, blockage_threshold),
        )

    def list_readings(
        self,
        page: int,
        per_page: int,
        location_id: int | None = None,
        sensor_status: str | None = None,
        pump_status: str | None = None,
        blockage_status: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        search: str | None = None,
        sort_by: str = "recorded_at",
        sort_dir: str = "desc",
    ) -> tuple[list[dict[str, Any]], int]:
        where_sql, params = self._build_filters(
            location_id, sensor_status, pump_status, blockage_status, start, end, search
        )
        order_col = DRAINAGE_SORT_MAP.get(sort_by, "d.recorded_at")
        order_dir = "ASC" if str(sort_dir).lower() == "asc" else "DESC"
        return self.paginate(
            f"SELECT COUNT(*) FROM drainage_data d JOIN locations l ON l.id = d.location_id {where_sql}",
            f"SELECT {DRAINAGE_SELECT} FROM drainage_data d "
            f"JOIN locations l ON l.id = d.location_id {where_sql} "
            f"ORDER BY {order_col} {order_dir}, d.id DESC",
            params,
            page,
            per_page,
        )

    def list_for_export(
        self,
        location_id: int | None = None,
        sensor_status: str | None = None,
        pump_status: str | None = None,
        blockage_status: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        search: str | None = None,
        limit: int = 5000,
    ) -> list[dict[str, Any]]:
        where_sql, params = self._build_filters(
            location_id, sensor_status, pump_status, blockage_status, start, end, search
        )
        return self.fetch_all(
            f"SELECT {DRAINAGE_SELECT} FROM drainage_data d "
            f"JOIN locations l ON l.id = d.location_id {where_sql} "
            "ORDER BY d.recorded_at DESC, d.id DESC LIMIT %s",
            (*params, limit),
        )

    def get_history_series(
        self,
        location_id: int | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[dict[str, Any]]:
        where: list[str] = []
        params: list[Any] = []
        if start:
            where.append("recorded_at >= %s")
            params.append(start)
        if end:
            where.append("recorded_at <= %s")
            params.append(end)
        if not start and not end:
            where.append("recorded_at >= (UTC_TIMESTAMP() - INTERVAL 72 HOUR)")
        if location_id is not None:
            where.append("location_id = %s")
            params.append(location_id)
        return self.fetch_all(
            f"""
            SELECT CONCAT(DATE(recorded_at), ' ', LPAD(HOUR(recorded_at), 2, '0'), ':00:00') AS label,
                   AVG(water_level_cm) AS avg_water_level_cm,
                   AVG(flow_rate_lps) AS avg_flow_rate_lps,
                   AVG(capacity_utilization_pct) AS avg_utilization_pct,
                   MAX(blockage_pct) AS max_blockage_pct
            FROM drainage_data
            WHERE {' AND '.join(where)}
            GROUP BY label
            ORDER BY label ASC
            """,
            params,
        )

    def create(self, payload: dict[str, Any], created_by: int | None, cursor: Any | None = None) -> int:
        return self.insert(
            """
            INSERT INTO drainage_data (
                location_id, water_level_cm, flow_rate_lps, capacity_utilization_pct,
                blockage_pct, blockage_status, pump_status, sensor_status, remarks, recorded_at, created_by
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                payload["location_id"],
                payload["water_level_cm"],
                payload["flow_rate_lps"],
                payload["capacity_utilization_pct"],
                payload["blockage_pct"],
                payload.get("blockage_status", "clear"),
                payload["pump_status"],
                payload["sensor_status"],
                payload.get("remarks"),
                payload["recorded_at"],
                created_by,
            ),
            cursor=cursor,
        )

    def update(self, record_id: int, fields: dict[str, Any], cursor: Any | None = None) -> int:
        allowlist = {
            "location_id",
            "water_level_cm",
            "flow_rate_lps",
            "capacity_utilization_pct",
            "blockage_pct",
            "blockage_status",
            "pump_status",
            "sensor_status",
            "remarks",
            "recorded_at",
        }
        updates = [(col, fields[col]) for col in fields if col in allowlist]
        if not updates:
            return 0
        set_sql = ", ".join(f"{col} = %s" for col, _ in updates)
        params = [val for _, val in updates] + [record_id]
        return self.execute(f"UPDATE drainage_data SET {set_sql} WHERE id = %s", params, cursor=cursor)

    def delete(self, record_id: int, cursor: Any | None = None) -> int:
        return self.execute("DELETE FROM drainage_data WHERE id = %s", (record_id,), cursor=cursor)

    def bulk_create(
        self,
        rows: Sequence[dict[str, Any]],
        created_by: int | None,
        cursor: Any | None = None,
    ) -> int:
        tuples = [
            (
                item["location_id"],
                item["water_level_cm"],
                item["flow_rate_lps"],
                item["capacity_utilization_pct"],
                item["blockage_pct"],
                item.get("blockage_status", "clear"),
                item["pump_status"],
                item["sensor_status"],
                item.get("remarks"),
                item["recorded_at"],
                created_by,
            )
            for item in rows
        ]
        return self.execute_many(
            """
            INSERT INTO drainage_data (
                location_id, water_level_cm, flow_rate_lps, capacity_utilization_pct,
                blockage_pct, blockage_status, pump_status, sensor_status, remarks, recorded_at, created_by
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            tuples,
            cursor=cursor,
        )
