"""Repository for the locations table."""

from __future__ import annotations

from typing import Any

from database.base_repository import BaseRepository

LOCATION_COLUMNS = (
    "id, code, name, district, latitude, longitude, elevation_m, impervious_ratio, "
    "drainage_capacity_lps, warning_water_level_cm, critical_water_level_cm, "
    "population_exposed, is_active, created_at, updated_at"
)


class LocationRepository(BaseRepository):
    def get_by_id(self, location_id: int, cursor: Any | None = None) -> dict[str, Any] | None:
        return self.fetch_one(
            f"SELECT {LOCATION_COLUMNS} FROM locations WHERE id = %s",
            (location_id,),
            cursor=cursor,
        )

    def get_by_code(self, code: str, cursor: Any | None = None) -> dict[str, Any] | None:
        return self.fetch_one(
            f"SELECT {LOCATION_COLUMNS} FROM locations WHERE code = %s",
            (code,),
            cursor=cursor,
        )

    def list_active(self, cursor: Any | None = None) -> list[dict[str, Any]]:
        return self.fetch_all(
            f"SELECT {LOCATION_COLUMNS} FROM locations WHERE is_active = 1 ORDER BY code ASC",
            cursor=cursor,
        )

    def list_locations(
        self,
        page: int,
        per_page: int,
        district: str | None = None,
        is_active: bool | None = None,
        search: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        where: list[str] = []
        params: list[Any] = []
        if district:
            where.append("district = %s")
            params.append(district)
        if is_active is not None:
            where.append("is_active = %s")
            params.append(1 if is_active else 0)
        if search:
            like = f"%{search}%"
            where.append("(code LIKE %s OR name LIKE %s OR district LIKE %s)")
            params.extend([like, like, like])
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        return self.paginate(
            f"SELECT COUNT(*) FROM locations {where_sql}",
            f"SELECT {LOCATION_COLUMNS} FROM locations {where_sql} ORDER BY code ASC, id ASC",
            params,
            page,
            per_page,
        )

    def create(self, payload: dict[str, Any], cursor: Any | None = None) -> int:
        return self.insert(
            """
            INSERT INTO locations (
                code, name, district, latitude, longitude, elevation_m,
                impervious_ratio, drainage_capacity_lps, warning_water_level_cm,
                critical_water_level_cm, population_exposed, is_active
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                payload["code"],
                payload["name"],
                payload.get("district"),
                payload["latitude"],
                payload["longitude"],
                payload["elevation_m"],
                payload["impervious_ratio"],
                payload["drainage_capacity_lps"],
                payload["warning_water_level_cm"],
                payload["critical_water_level_cm"],
                payload["population_exposed"],
                1 if payload.get("is_active", True) else 0,
            ),
            cursor=cursor,
        )

    def update(self, location_id: int, fields: dict[str, Any], cursor: Any | None = None) -> int:
        allowlist = {
            "name",
            "district",
            "latitude",
            "longitude",
            "elevation_m",
            "impervious_ratio",
            "drainage_capacity_lps",
            "warning_water_level_cm",
            "critical_water_level_cm",
            "population_exposed",
            "is_active",
        }
        updates = [(col, fields[col]) for col in fields if col in allowlist]
        if not updates:
            return 0
        set_sql = ", ".join(f"{col} = %s" for col, _ in updates)
        params = [val for _, val in updates] + [location_id]
        return self.execute(f"UPDATE locations SET {set_sql} WHERE id = %s", params, cursor=cursor)

    def deactivate(self, location_id: int, cursor: Any | None = None) -> int:
        return self.execute(
            "UPDATE locations SET is_active = 0 WHERE id = %s",
            (location_id,),
            cursor=cursor,
        )
