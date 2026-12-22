"""Repository for the weather_observations table."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from database.base_repository import BaseRepository

WEATHER_SELECT = """
    w.id, w.location_id, l.code AS location_code, l.name AS location_name,
    w.temperature_c, w.humidity_pct, w.pressure_hpa, w.wind_speed_kmh,
    w.wind_direction_deg, w.cloud_cover_pct, w.condition_text, w.source,
    w.observed_at, w.created_at
"""


class WeatherRepository(BaseRepository):
    def get_by_id(self, record_id: int, cursor: Any | None = None) -> dict[str, Any] | None:
        return self.fetch_one(
            f"SELECT {WEATHER_SELECT} FROM weather_observations w "
            "JOIN locations l ON l.id = w.location_id WHERE w.id = %s",
            (record_id,),
            cursor=cursor,
        )

    def get_latest_for_location(self, location_id: int, cursor: Any | None = None) -> dict[str, Any] | None:
        return self.fetch_one(
            f"SELECT {WEATHER_SELECT} FROM weather_observations w "
            "JOIN locations l ON l.id = w.location_id "
            "WHERE w.location_id = %s ORDER BY w.observed_at DESC, w.id DESC LIMIT 1",
            (location_id,),
            cursor=cursor,
        )

    def get_latest_per_location(self) -> list[dict[str, Any]]:
        return self.fetch_all(
            """
            SELECT * FROM (
                SELECT w.id, w.location_id, l.code AS location_code, l.name AS location_name,
                       w.temperature_c, w.humidity_pct, w.pressure_hpa, w.wind_speed_kmh,
                       w.wind_direction_deg, w.cloud_cover_pct, w.condition_text, w.source,
                       w.observed_at, w.created_at,
                       ROW_NUMBER() OVER (PARTITION BY w.location_id ORDER BY w.observed_at DESC, w.id DESC) AS rn
                FROM weather_observations w
                JOIN locations l ON l.id = w.location_id
                WHERE l.is_active = 1
            ) ranked
            WHERE ranked.rn = 1
            ORDER BY ranked.location_code ASC
            """
        )

    def list_observations(
        self,
        page: int,
        per_page: int,
        location_id: int | None = None,
        source: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        where: list[str] = []
        params: list[Any] = []
        if location_id is not None:
            where.append("w.location_id = %s")
            params.append(location_id)
        if source:
            where.append("w.source = %s")
            params.append(source)
        if start:
            where.append("w.observed_at >= %s")
            params.append(start)
        if end:
            where.append("w.observed_at <= %s")
            params.append(end)
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        return self.paginate(
            f"SELECT COUNT(*) FROM weather_observations w {where_sql}",
            f"SELECT {WEATHER_SELECT} FROM weather_observations w "
            f"JOIN locations l ON l.id = w.location_id {where_sql} "
            "ORDER BY w.observed_at DESC, w.id DESC",
            params,
            page,
            per_page,
        )

    def create(self, payload: dict[str, Any], cursor: Any | None = None) -> int:
        return self.insert(
            """
            INSERT INTO weather_observations (
                location_id, temperature_c, humidity_pct, pressure_hpa,
                wind_speed_kmh, wind_direction_deg, cloud_cover_pct,
                condition_text, source, observed_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                payload["location_id"],
                payload.get("temperature_c"),
                payload.get("humidity_pct"),
                payload.get("pressure_hpa"),
                payload.get("wind_speed_kmh"),
                payload.get("wind_direction_deg"),
                payload.get("cloud_cover_pct"),
                payload.get("condition_text"),
                payload["source"],
                payload["observed_at"],
            ),
            cursor=cursor,
        )
