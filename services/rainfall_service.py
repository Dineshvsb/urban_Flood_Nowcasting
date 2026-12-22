"""Rainfall telemetry service: CRUD, charts, CSV export, and Open-Meteo sync."""

from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Any

from database.connection import DatabaseManager
from repositories.admin_repo import AdminRepository
from repositories.location_repo import LocationRepository
from repositories.rainfall_repo import RainfallRepository
from services.dashboard_service import _safe_csv_cell
from services.weather_service import WeatherService
from utils.exceptions import NotFoundError, ValidationError


def _origin_label(source: str | None) -> str:
    s = str(source or "").lower()
    if s in {"api", "open-meteo", "openweather"}:
        return "live_api"
    if s in {"simulated"}:
        return "simulated"
    if s in {"sensor", "radar"}:
        return "telemetry"
    return "manual"


class RainfallService:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db
        self.rainfall = RainfallRepository(db)
        self.locations = LocationRepository(db)
        self.admin = AdminRepository(db)

    @staticmethod
    def _decorate(row: dict[str, Any]) -> dict[str, Any]:
        return {**row, "data_origin": _origin_label(row.get("source"))}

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
        if start and end and start > end:
            raise ValidationError("start datetime must be <= end datetime.")
        items, total = self.rainfall.list_readings(
            page,
            per_page,
            location_id=location_id,
            source=source,
            start=start,
            end=end,
            search=search,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )
        return [self._decorate(r) for r in items], total

    def get_by_id(self, record_id: int) -> dict[str, Any]:
        record = self.rainfall.get_by_id(record_id)
        if not record:
            raise NotFoundError(f"Rainfall record {record_id} not found.")
        return self._decorate(record)

    def get_latest_per_location(self) -> list[dict[str, Any]]:
        return [self._decorate(r) for r in self.rainfall.get_latest_per_location()]

    def get_summary(self, hours: int, location_id: int | None = None) -> dict[str, Any]:
        if location_id is not None and not self.locations.get_by_id(location_id):
            raise NotFoundError(f"Location {location_id} not found.")
        stats = self.rainfall.get_summary(hours, location_id=location_id)
        return {"window_hours": hours, "location_id": location_id, **stats}

    def get_charts(
        self,
        location_id: int | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> dict[str, Any]:
        if start and end and start > end:
            raise ValidationError("start datetime must be <= end datetime.")
        if location_id is not None and not self.locations.get_by_id(location_id):
            raise NotFoundError(f"Location {location_id} not found.")
        return {
            "hourly": self.rainfall.get_hourly_series(location_id=location_id, start=start, end=end),
            "daily": self.rainfall.get_daily_series(location_id=location_id, start=start, end=end),
            "weekly": self.rainfall.get_weekly_series(location_id=location_id),
            "location_comparison": self.rainfall.get_location_comparison(start=start, end=end),
        }

    def create_reading(
        self,
        payload: dict[str, Any],
        actor_id: int | None,
        req_meta: dict[str, str | None] | None = None,
    ) -> dict[str, Any]:
        if not self.locations.get_by_id(payload["location_id"]):
            raise NotFoundError(f"Location {payload['location_id']} not found.")
        req_meta = req_meta or {}
        with self.db.transaction() as cur:
            new_id = self.rainfall.create(payload, created_by=actor_id, cursor=cur)
            self.admin.log_action(
                user_id=actor_id,
                action="rainfall.create",
                entity_type="rainfall_data",
                entity_id=new_id,
                details={"location_id": payload["location_id"], "source": payload["source"], "mm_hr": payload["rainfall_mm_hr"]},
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
            created = self.rainfall.get_by_id(new_id, cursor=cur)
        return self._decorate(created or {"id": new_id})

    def update_reading(
        self,
        record_id: int,
        fields: dict[str, Any],
        actor_id: int | None,
        req_meta: dict[str, str | None] | None = None,
    ) -> dict[str, Any]:
        existing = self.rainfall.get_by_id(record_id)
        if not existing:
            raise NotFoundError(f"Rainfall record {record_id} not found.")
        if not fields:
            raise ValidationError("No updatable fields provided.")
        if "location_id" in fields and not self.locations.get_by_id(fields["location_id"]):
            raise NotFoundError(f"Location {fields['location_id']} not found.")
        req_meta = req_meta or {}
        with self.db.transaction() as cur:
            self.rainfall.update(record_id, fields, cursor=cur)
            self.admin.log_action(
                user_id=actor_id,
                action="rainfall.update",
                entity_type="rainfall_data",
                entity_id=record_id,
                details={"updated_fields": sorted(fields.keys())},
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
            updated = self.rainfall.get_by_id(record_id, cursor=cur)
        return self._decorate(updated or existing)

    def delete_reading(
        self,
        record_id: int,
        actor_id: int | None,
        req_meta: dict[str, str | None] | None = None,
    ) -> dict[str, Any]:
        existing = self.rainfall.get_by_id(record_id)
        if not existing:
            raise NotFoundError(f"Rainfall record {record_id} not found.")
        req_meta = req_meta or {}
        with self.db.transaction() as cur:
            self.rainfall.delete(record_id, cursor=cur)
            self.admin.log_action(
                user_id=actor_id,
                action="rainfall.delete",
                entity_type="rainfall_data",
                entity_id=record_id,
                details={"location_id": existing["location_id"], "source": existing["source"]},
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
        return {"deleted": True, "id": record_id}

    def bulk_create(self, rows: list[dict[str, Any]], actor_id: int | None) -> dict[str, int]:
        if not rows:
            raise ValidationError("records list must not be empty.")
        if len(rows) > 500:
            raise ValidationError("Maximum 500 rainfall records allowed per bulk request.")

        for loc_id in {int(r["location_id"]) for r in rows}:
            if not self.locations.get_by_id(loc_id):
                raise NotFoundError(f"Location {loc_id} not found.")

        with self.db.transaction() as cur:
            inserted = self.rainfall.bulk_create(rows, created_by=actor_id, cursor=cur)
        return {"inserted": inserted}

    def export_csv(
        self,
        location_id: int | None = None,
        source: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        search: str | None = None,
    ) -> str:
        rows = self.rainfall.list_for_export(location_id, source, start, end, search)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "id", "location_code", "location_name", "rainfall_mm_hr", "rainfall_1h_mm",
            "rainfall_3h_mm", "rainfall_24h_mm", "duration_min", "source", "data_origin",
            "remarks", "recorded_at",
        ])
        for r in rows:
            writer.writerow([
                _safe_csv_cell(r.get("id")),
                _safe_csv_cell(r.get("location_code")),
                _safe_csv_cell(r.get("location_name")),
                _safe_csv_cell(r.get("rainfall_mm_hr")),
                _safe_csv_cell(r.get("rainfall_1h_mm")),
                _safe_csv_cell(r.get("rainfall_3h_mm")),
                _safe_csv_cell(r.get("rainfall_24h_mm")),
                _safe_csv_cell(r.get("duration_min")),
                _safe_csv_cell(r.get("source")),
                _safe_csv_cell(_origin_label(r.get("source"))),
                _safe_csv_cell(r.get("remarks")),
                _safe_csv_cell(r.get("recorded_at")),
            ])
        return buf.getvalue()

    def sync_from_open_meteo(
        self,
        weather_service: WeatherService,
        actor_id: int | None,
        location_id: int | None = None,
        req_meta: dict[str, str | None] | None = None,
    ) -> dict[str, Any]:
        """Fetch live precipitation from Open-Meteo and store clearly tagged as source='api'."""
        if not weather_service.external_enabled:
            return {
                "mode": "disabled",
                "synced": 0,
                "records": [],
                "message": "Live Open-Meteo sync is disabled. Set WEATHER_EXTERNAL_ENABLED=true in .env to enable outbound API calls.",
            }
        targets = [self.locations.get_by_id(location_id)] if location_id is not None else self.locations.list_active()
        targets = [t for t in targets if t]
        if location_id is not None and not targets:
            raise NotFoundError(f"Location {location_id} not found.")

        saved: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        req_meta = req_meta or {}
        for loc in targets:
            live = weather_service.fetch_open_meteo_rainfall(loc)
            if not live:
                errors.append({"location_id": loc["id"], "code": loc["code"], "error": "Open-Meteo request failed"})
                continue
            row = self.create_reading(live, actor_id=actor_id, req_meta=req_meta)
            saved.append(row)
        return {
            "mode": "live_api",
            "synced": len(saved),
            "failed": len(errors),
            "records": saved,
            "errors": errors,
        }
