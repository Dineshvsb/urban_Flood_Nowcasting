"""Repository for the rainfall_data table."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Sequence

from database.base_repository import BaseRepository

RAINFALL_SELECT = """
    r.id, r.location_id, l.code AS location_code, l.name AS location_name,
    r.rainfall_mm_hr, r.rainfall_1h_mm, r.rainfall_3h_mm, r.rainfall_24h_mm,
    r.duration_min, r.source, r.remarks, r.recorded_at, r.created_by, r.created_at
"""

RAINFALL_SORT_MAP = {
    "recorded_at": "r.recorded_at",
    "rainfall_mm_hr": "r.rainfall_mm_hr",
    "rainfall_1h_mm": "r.rainfall_1h_mm",
    "rainfall_24h_mm": "r.rainfall_24h_mm",
    "source": "r.source",
    "location_code": "l.code",
}


class RainfallRepository(BaseRepository):
    @staticmethod
    def _build_filters(
        location_id: int | None = None,
        source: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        search: str | None = None,
    ) -> tuple[str, list[Any]]:
        where: list[str] = []
        params: list[Any] = []
        if location_id is not None:
            where.append("r.location_id = %s")
            params.append(location_id)
        if source:
            where.append("r.source = %s")
            params.append(source)
        if start:
            where.append("r.recorded_at >= %s")
            params.append(start)
        if end:
            where.append("r.recorded_at <= %s")
            params.append(end)
        if search:
            like = f"%{search}%"
            where.append("(l.code LIKE %s OR l.name LIKE %s OR COALESCE(r.remarks, '') LIKE %s OR r.source LIKE %s)")
            params.extend([like, like, like, like])
        return (f"WHERE {' AND '.join(where)}" if where else ""), params

    def get_by_id(self, record_id: int, cursor: Any | None = None) -> dict[str, Any] | None:
        return self.fetch_one(
            f"SELECT {RAINFALL_SELECT} FROM rainfall_data r "
            "JOIN locations l ON l.id = r.location_id WHERE r.id = %s",
            (record_id,),
            cursor=cursor,
        )

    def get_latest_for_location(self, location_id: int, cursor: Any | None = None) -> dict[str, Any] | None:
        return self.fetch_one(
            f"SELECT {RAINFALL_SELECT} FROM rainfall_data r "
            "JOIN locations l ON l.id = r.location_id "
            "WHERE r.location_id = %s ORDER BY r.recorded_at DESC, r.id DESC LIMIT 1",
            (location_id,),
            cursor=cursor,
        )

    def get_latest_per_location(self) -> list[dict[str, Any]]:
        return self.fetch_all(
            """
            SELECT * FROM (
                SELECT r.id, r.location_id, l.code AS location_code, l.name AS location_name,
                       r.rainfall_mm_hr, r.rainfall_1h_mm, r.rainfall_3h_mm, r.rainfall_24h_mm,
                       r.duration_min, r.source, r.remarks, r.recorded_at, r.created_at,
                       ROW_NUMBER() OVER (PARTITION BY r.location_id ORDER BY r.recorded_at DESC, r.id DESC) AS rn
                FROM rainfall_data r
                JOIN locations l ON l.id = r.location_id
                WHERE l.is_active = 1
            ) ranked
            WHERE ranked.rn = 1
            ORDER BY ranked.location_code ASC
            """
        )

    def list_readings(
        self,
        page: int,
        per_page: int,
        location_id: int | None = None,
        source: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        search: str | None = None,
        sort_by: str = "recorded_at",
        sort_dir: str = "desc",
    ) -> tuple[list[dict[str, Any]], int]:
        where_sql, params = self._build_filters(location_id, source, start, end, search)
        order_col = RAINFALL_SORT_MAP.get(sort_by, "r.recorded_at")
        order_dir = "ASC" if str(sort_dir).lower() == "asc" else "DESC"
        return self.paginate(
            f"SELECT COUNT(*) FROM rainfall_data r JOIN locations l ON l.id = r.location_id {where_sql}",
            f"SELECT {RAINFALL_SELECT} FROM rainfall_data r "
            f"JOIN locations l ON l.id = r.location_id {where_sql} "
            f"ORDER BY {order_col} {order_dir}, r.id DESC",
            params,
            page,
            per_page,
        )

    def list_for_export(
        self,
        location_id: int | None = None,
        source: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        search: str | None = None,
        limit: int = 5000,
    ) -> list[dict[str, Any]]:
        where_sql, params = self._build_filters(location_id, source, start, end, search)
        return self.fetch_all(
            f"SELECT {RAINFALL_SELECT} FROM rainfall_data r "
            f"JOIN locations l ON l.id = r.location_id {where_sql} "
            "ORDER BY r.recorded_at DESC, r.id DESC LIMIT %s",
            (*params, limit),
        )

    def get_summary(self, hours: int, location_id: int | None = None) -> dict[str, Any]:
        where = ["recorded_at >= (UTC_TIMESTAMP() - INTERVAL %s HOUR)"]
        params: list[Any] = [hours]
        if location_id is not None:
            where.append("location_id = %s")
            params.append(location_id)
        row = self.fetch_one(
            f"""
            SELECT COUNT(*) AS sample_count,
                   COALESCE(AVG(rainfall_mm_hr), 0) AS avg_mm_hr,
                   COALESCE(MAX(rainfall_mm_hr), 0) AS max_mm_hr,
                   COALESCE(MIN(rainfall_mm_hr), 0) AS min_mm_hr,
                   COALESCE(MAX(rainfall_24h_mm), 0) AS peak_24h_mm
            FROM rainfall_data
            WHERE {' AND '.join(where)}
            """,
            params,
        )
        return row or {}

    def get_hourly_series(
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
            where.append("recorded_at >= (UTC_TIMESTAMP() - INTERVAL 48 HOUR)")
        if location_id is not None:
            where.append("location_id = %s")
            params.append(location_id)
        return self.fetch_all(
            f"""
            SELECT CONCAT(DATE(recorded_at), ' ', LPAD(HOUR(recorded_at), 2, '0'), ':00:00') AS label,
                   AVG(rainfall_mm_hr) AS avg_mm,
                   MAX(rainfall_mm_hr) AS max_mm,
                   COUNT(*) AS samples
            FROM rainfall_data
            WHERE {' AND '.join(where)}
            GROUP BY label
            ORDER BY label ASC
            """,
            params,
        )

    def get_daily_series(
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
            where.append("recorded_at >= (UTC_TIMESTAMP() - INTERVAL 14 DAY)")
        if location_id is not None:
            where.append("location_id = %s")
            params.append(location_id)
        return self.fetch_all(
            f"""
            SELECT CAST(DATE(recorded_at) AS CHAR) AS label,
                   SUM(rainfall_mm_hr) AS total_mm,
                   AVG(rainfall_mm_hr) AS avg_mm,
                   MAX(rainfall_mm_hr) AS max_mm
            FROM rainfall_data
            WHERE {' AND '.join(where)}
            GROUP BY label
            ORDER BY label ASC
            """,
            params,
        )

    def get_weekly_series(self, location_id: int | None = None) -> list[dict[str, Any]]:
        where = ["recorded_at >= (UTC_TIMESTAMP() - INTERVAL 12 WEEK)"]
        params: list[Any] = []
        if location_id is not None:
            where.append("location_id = %s")
            params.append(location_id)
        return self.fetch_all(
            f"""
            SELECT CONCAT(YEAR(recorded_at), '-W', LPAD(WEEK(recorded_at, 1), 2, '0')) AS label,
                   SUM(rainfall_mm_hr) AS total_mm,
                   AVG(rainfall_mm_hr) AS avg_mm,
                   MAX(rainfall_mm_hr) AS max_mm
            FROM rainfall_data
            WHERE {' AND '.join(where)}
            GROUP BY label
            ORDER BY label ASC
            """,
            params,
        )

    def get_location_comparison(
        self,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[dict[str, Any]]:
        where: list[str] = []
        params: list[Any] = []
        if start:
            where.append("r.recorded_at >= %s")
            params.append(start)
        if end:
            where.append("r.recorded_at <= %s")
            params.append(end)
        join_extra = f"AND {' AND '.join(where)}" if where else ""
        return self.fetch_all(
            f"""
            SELECT l.id AS location_id, l.code, l.name,
                   COALESCE(AVG(r.rainfall_mm_hr), 0) AS avg_mm,
                   COALESCE(MAX(r.rainfall_mm_hr), 0) AS max_mm,
                   COUNT(r.id) AS samples
            FROM locations l
            LEFT JOIN rainfall_data r ON r.location_id = l.id {join_extra}
            WHERE l.is_active = 1
            GROUP BY l.id, l.code, l.name
            ORDER BY avg_mm DESC, l.code ASC
            """,
            params,
        )

    def create(self, payload: dict[str, Any], created_by: int | None, cursor: Any | None = None) -> int:
        return self.insert(
            """
            INSERT INTO rainfall_data (
                location_id, rainfall_mm_hr, rainfall_1h_mm, rainfall_3h_mm,
                rainfall_24h_mm, duration_min, source, remarks, recorded_at, created_by
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                payload["location_id"],
                payload["rainfall_mm_hr"],
                payload["rainfall_1h_mm"],
                payload["rainfall_3h_mm"],
                payload["rainfall_24h_mm"],
                payload["duration_min"],
                payload["source"],
                payload.get("remarks"),
                payload["recorded_at"],
                created_by,
            ),
            cursor=cursor,
        )

    def update(self, record_id: int, fields: dict[str, Any], cursor: Any | None = None) -> int:
        allowlist = {
            "location_id",
            "rainfall_mm_hr",
            "rainfall_1h_mm",
            "rainfall_3h_mm",
            "rainfall_24h_mm",
            "duration_min",
            "source",
            "remarks",
            "recorded_at",
        }
        updates = [(col, fields[col]) for col in fields if col in allowlist]
        if not updates:
            return 0
        set_sql = ", ".join(f"{col} = %s" for col, _ in updates)
        params = [val for _, val in updates] + [record_id]
        return self.execute(f"UPDATE rainfall_data SET {set_sql} WHERE id = %s", params, cursor=cursor)

    def delete(self, record_id: int, cursor: Any | None = None) -> int:
        return self.execute("DELETE FROM rainfall_data WHERE id = %s", (record_id,), cursor=cursor)

    def bulk_create(
        self,
        rows: Sequence[dict[str, Any]],
        created_by: int | None,
        cursor: Any | None = None,
    ) -> int:
        tuples = [
            (
                item["location_id"],
                item["rainfall_mm_hr"],
                item["rainfall_1h_mm"],
                item["rainfall_3h_mm"],
                item["rainfall_24h_mm"],
                item["duration_min"],
                item["source"],
                item.get("remarks"),
                item["recorded_at"],
                created_by,
            )
            for item in rows
        ]
        return self.execute_many(
            """
            INSERT INTO rainfall_data (
                location_id, rainfall_mm_hr, rainfall_1h_mm, rainfall_3h_mm,
                rainfall_24h_mm, duration_min, source, remarks, recorded_at, created_by
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            tuples,
            cursor=cursor,
        )
