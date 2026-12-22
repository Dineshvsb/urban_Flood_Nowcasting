"""Repository for the flood_history table."""

from __future__ import annotations

from datetime import date
from typing import Any

from database.base_repository import BaseRepository

HISTORY_SELECT = """
    h.id, h.location_id, l.code AS location_code, l.name AS location_name,
    h.event_date, h.peak_rainfall_mm_hr, h.total_rainfall_mm,
    h.peak_water_depth_cm, h.duration_minutes, h.severity,
    h.affected_area_sqkm, h.casualties, h.damage_estimate_usd,
    h.notes, h.source, h.created_by, h.created_at
"""


class FloodHistoryRepository(BaseRepository):
    def get_by_id(self, record_id: int, cursor: Any | None = None) -> dict[str, Any] | None:
        return self.fetch_one(
            f"SELECT {HISTORY_SELECT} FROM flood_history h "
            "JOIN locations l ON l.id = h.location_id WHERE h.id = %s",
            (record_id,),
            cursor=cursor,
        )

    def list_events(
        self,
        page: int,
        per_page: int,
        location_id: int | None = None,
        severity: str | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        where: list[str] = []
        params: list[Any] = []
        if location_id is not None:
            where.append("h.location_id = %s")
            params.append(location_id)
        if severity:
            where.append("h.severity = %s")
            params.append(severity)
        if start_date:
            where.append("h.event_date >= %s")
            params.append(start_date)
        if end_date:
            where.append("h.event_date <= %s")
            params.append(end_date)
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        return self.paginate(
            f"SELECT COUNT(*) FROM flood_history h {where_sql}",
            f"SELECT {HISTORY_SELECT} FROM flood_history h "
            f"JOIN locations l ON l.id = h.location_id {where_sql} "
            "ORDER BY h.event_date DESC, h.id DESC",
            params,
            page,
            per_page,
        )

    def create(self, payload: dict[str, Any], created_by: int | None, cursor: Any | None = None) -> int:
        return self.insert(
            """
            INSERT INTO flood_history (
                location_id, event_date, peak_rainfall_mm_hr, total_rainfall_mm,
                peak_water_depth_cm, duration_minutes, severity,
                affected_area_sqkm, casualties, damage_estimate_usd,
                notes, source, created_by
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                payload["location_id"],
                payload["event_date"],
                payload["peak_rainfall_mm_hr"],
                payload["total_rainfall_mm"],
                payload["peak_water_depth_cm"],
                payload["duration_minutes"],
                payload["severity"],
                payload.get("affected_area_sqkm"),
                payload["casualties"],
                payload.get("damage_estimate_usd"),
                payload.get("notes"),
                payload.get("source"),
                created_by,
            ),
            cursor=cursor,
        )
