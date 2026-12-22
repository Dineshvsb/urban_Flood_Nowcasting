"""Drainage telemetry service with configurable condition classification, CRUD, charts, and CSV export."""

from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Any

from database.connection import DatabaseManager
from repositories.admin_repo import AdminRepository
from repositories.drainage_repo import DrainageRepository
from repositories.location_repo import LocationRepository
from services.dashboard_service import _safe_csv_cell
from utils.exceptions import NotFoundError, ValidationError


def load_drainage_thresholds(config: dict[str, str]) -> dict[str, float]:
    return {
        "warning_utilization_pct": float(config.get("drainage_warning_utilization_pct", 65.0)),
        "critical_utilization_pct": float(config.get("drainage_critical_utilization_pct", 85.0)),
        "warning_blockage_pct": float(config.get("drainage_warning_blockage_pct", 30.0)),
        "blocked_pct": float(config.get("drainage_blocked_pct", 70.0)),
    }


def classify_drainage_condition(row: dict[str, Any], thresholds: dict[str, float]) -> str:
    """Classify a drainage reading as normal, warning, critical, or blocked."""
    blockage = float(row.get("blockage_pct") or 0.0)
    blockage_status = str(row.get("blockage_status") or "clear").lower()
    util = float(row.get("capacity_utilization_pct") or 0.0)
    water = float(row.get("water_level_cm") or 0.0)
    warn_water = float(row.get("warning_water_level_cm") or 30.0)
    crit_water = float(row.get("critical_water_level_cm") or 60.0)
    pump = str(row.get("pump_status") or "auto").lower()
    sensor = str(row.get("sensor_status") or "online").lower()

    if blockage >= thresholds["blocked_pct"] or blockage_status == "blocked":
        return "blocked"
    if util >= thresholds["critical_utilization_pct"] or water >= crit_water or pump == "fault" or sensor == "offline":
        return "critical"
    if (
        util >= thresholds["warning_utilization_pct"]
        or blockage >= thresholds["warning_blockage_pct"]
        or water >= warn_water
        or blockage_status == "partial"
        or sensor == "degraded"
    ):
        return "warning"
    return "normal"


def _sync_blockage_status(payload: dict[str, Any], thresholds: dict[str, float]) -> dict[str, Any]:
    if not payload.get("blockage_status"):
        blockage = float(payload.get("blockage_pct") or 0.0)
        if blockage >= thresholds["blocked_pct"]:
            payload["blockage_status"] = "blocked"
        elif blockage >= thresholds["warning_blockage_pct"]:
            payload["blockage_status"] = "partial"
        else:
            payload["blockage_status"] = "clear"
    return payload


class DrainageService:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db
        self.drainage = DrainageRepository(db)
        self.locations = LocationRepository(db)
        self.admin = AdminRepository(db)

    def _thresholds(self) -> dict[str, float]:
        return load_drainage_thresholds(self.admin.get_config_map())

    def _decorate(self, row: dict[str, Any], thresholds: dict[str, float]) -> dict[str, Any]:
        return {**row, "condition": classify_drainage_condition(row, thresholds)}

    @staticmethod
    def _fill_utilization(payload: dict[str, Any], location: dict[str, Any]) -> dict[str, Any]:
        if payload.get("capacity_utilization_pct") is None:
            capacity = float(location["drainage_capacity_lps"])
            flow = float(payload["flow_rate_lps"])
            payload["capacity_utilization_pct"] = round((flow / capacity) * 100.0, 2) if capacity > 0 else 0.0
        return payload

    def list_readings(
        self,
        page: int,
        per_page: int,
        location_id: int | None = None,
        sensor_status: str | None = None,
        pump_status: str | None = None,
        blockage_status: str | None = None,
        condition: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        search: str | None = None,
        sort_by: str = "recorded_at",
        sort_dir: str = "desc",
    ) -> tuple[list[dict[str, Any]], int]:
        if start and end and start > end:
            raise ValidationError("start datetime must be <= end datetime.")
        thresholds = self._thresholds()
        items, total = self.drainage.list_readings(
            page,
            per_page,
            location_id=location_id,
            sensor_status=sensor_status,
            pump_status=pump_status,
            blockage_status=blockage_status,
            start=start,
            end=end,
            search=search,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )
        decorated = [self._decorate(r, thresholds) for r in items]
        if condition:
            filtered = [r for r in decorated if r["condition"] == condition]
            return filtered, len(filtered)
        return decorated, total

    def get_by_id(self, record_id: int) -> dict[str, Any]:
        record = self.drainage.get_by_id(record_id)
        if not record:
            raise NotFoundError(f"Drainage record {record_id} not found.")
        return self._decorate(record, self._thresholds())

    def get_latest_per_location(self) -> list[dict[str, Any]]:
        thresholds = self._thresholds()
        return [self._decorate(r, thresholds) for r in self.drainage.get_latest_per_location()]

    def get_critical_locations(self) -> dict[str, Any]:
        thresholds = self._thresholds()
        items = self.drainage.get_critical_locations(
            thresholds["critical_utilization_pct"],
            thresholds["warning_blockage_pct"],
        )
        return {
            "thresholds": thresholds,
            "locations": [self._decorate(r, thresholds) for r in items],
        }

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
        thresholds = self._thresholds()
        latest = [self._decorate(r, thresholds) for r in self.drainage.get_latest_per_location()]
        counts = {"normal": 0, "warning": 0, "critical": 0, "blocked": 0}
        for row in latest:
            counts[row["condition"]] = counts.get(row["condition"], 0) + 1
        return {
            "thresholds": thresholds,
            "history": self.drainage.get_history_series(location_id=location_id, start=start, end=end),
            "location_comparison": latest,
            "condition_counts": counts,
        }

    def create_reading(
        self,
        payload: dict[str, Any],
        actor_id: int | None,
        req_meta: dict[str, str | None] | None = None,
    ) -> dict[str, Any]:
        location = self.locations.get_by_id(payload["location_id"])
        if not location:
            raise NotFoundError(f"Location {payload['location_id']} not found.")
        thresholds = self._thresholds()
        enriched = _sync_blockage_status(self._fill_utilization(dict(payload), location), thresholds)
        req_meta = req_meta or {}
        with self.db.transaction() as cur:
            new_id = self.drainage.create(enriched, created_by=actor_id, cursor=cur)
            self.admin.log_action(
                user_id=actor_id,
                action="drainage.create",
                entity_type="drainage_data",
                entity_id=new_id,
                details={"location_id": enriched["location_id"], "water_level_cm": enriched["water_level_cm"]},
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
            created = self.drainage.get_by_id(new_id, cursor=cur)
            from services.alert_service import AlertService

            triggered_alerts = AlertService(self.db).evaluate_location_in_tx(
                location,
                cursor=cur,
                drainage=created or enriched,
            )
        decorated = self._decorate(created or {"id": new_id}, thresholds)
        if triggered_alerts:
            decorated["alerts_triggered"] = len(triggered_alerts)
        return decorated

    def update_reading(
        self,
        record_id: int,
        fields: dict[str, Any],
        actor_id: int | None,
        req_meta: dict[str, str | None] | None = None,
    ) -> dict[str, Any]:
        existing = self.drainage.get_by_id(record_id)
        if not existing:
            raise NotFoundError(f"Drainage record {record_id} not found.")
        if not fields:
            raise ValidationError("No updatable fields provided.")
        target_loc_id = int(fields.get("location_id", existing["location_id"]))
        location = self.locations.get_by_id(target_loc_id)
        if not location:
            raise NotFoundError(f"Location {target_loc_id} not found.")
        thresholds = self._thresholds()
        updates = dict(fields)
        if "flow_rate_lps" in updates and "capacity_utilization_pct" not in updates:
            cap = float(location["drainage_capacity_lps"])
            updates["capacity_utilization_pct"] = round((float(updates["flow_rate_lps"]) / cap) * 100.0, 2) if cap > 0 else 0.0
        if "blockage_pct" in updates and "blockage_status" not in updates:
            pct = float(updates["blockage_pct"])
            updates["blockage_status"] = "blocked" if pct >= thresholds["blocked_pct"] else ("partial" if pct >= thresholds["warning_blockage_pct"] else "clear")
        req_meta = req_meta or {}
        with self.db.transaction() as cur:
            self.drainage.update(record_id, updates, cursor=cur)
            self.admin.log_action(
                user_id=actor_id,
                action="drainage.update",
                entity_type="drainage_data",
                entity_id=record_id,
                details={"updated_fields": sorted(updates.keys())},
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
            updated = self.drainage.get_by_id(record_id, cursor=cur)
        return self._decorate(updated or existing, thresholds)

    def delete_reading(
        self,
        record_id: int,
        actor_id: int | None,
        req_meta: dict[str, str | None] | None = None,
    ) -> dict[str, Any]:
        existing = self.drainage.get_by_id(record_id)
        if not existing:
            raise NotFoundError(f"Drainage record {record_id} not found.")
        req_meta = req_meta or {}
        with self.db.transaction() as cur:
            self.drainage.delete(record_id, cursor=cur)
            self.admin.log_action(
                user_id=actor_id,
                action="drainage.delete",
                entity_type="drainage_data",
                entity_id=record_id,
                details={"location_id": existing["location_id"]},
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
        return {"deleted": True, "id": record_id}

    def bulk_create(self, rows: list[dict[str, Any]], actor_id: int | None) -> dict[str, int]:
        if not rows:
            raise ValidationError("records list must not be empty.")
        if len(rows) > 500:
            raise ValidationError("Maximum 500 drainage records allowed per bulk request.")

        thresholds = self._thresholds()
        loc_cache: dict[int, dict[str, Any]] = {}
        enriched_rows: list[dict[str, Any]] = []
        for row in rows:
            loc_id = int(row["location_id"])
            if loc_id not in loc_cache:
                loc = self.locations.get_by_id(loc_id)
                if not loc:
                    raise NotFoundError(f"Location {loc_id} not found.")
                loc_cache[loc_id] = loc
            enriched_rows.append(_sync_blockage_status(self._fill_utilization(dict(row), loc_cache[loc_id]), thresholds))

        with self.db.transaction() as cur:
            inserted = self.drainage.bulk_create(enriched_rows, created_by=actor_id, cursor=cur)
        return {"inserted": inserted}

    def export_csv(
        self,
        location_id: int | None = None,
        sensor_status: str | None = None,
        pump_status: str | None = None,
        blockage_status: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        search: str | None = None,
    ) -> str:
        thresholds = self._thresholds()
        rows = self.drainage.list_for_export(
            location_id, sensor_status, pump_status, blockage_status, start, end, search
        )
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "id", "location_code", "location_name", "water_level_cm", "flow_rate_lps",
            "capacity_utilization_pct", "blockage_pct", "blockage_status", "condition",
            "pump_status", "sensor_status", "remarks", "recorded_at",
        ])
        for r in rows:
            cond = classify_drainage_condition(r, thresholds)
            writer.writerow([
                _safe_csv_cell(r.get("id")),
                _safe_csv_cell(r.get("location_code")),
                _safe_csv_cell(r.get("location_name")),
                _safe_csv_cell(r.get("water_level_cm")),
                _safe_csv_cell(r.get("flow_rate_lps")),
                _safe_csv_cell(r.get("capacity_utilization_pct")),
                _safe_csv_cell(r.get("blockage_pct")),
                _safe_csv_cell(r.get("blockage_status")),
                _safe_csv_cell(cond),
                _safe_csv_cell(r.get("pump_status")),
                _safe_csv_cell(r.get("sensor_status")),
                _safe_csv_cell(r.get("remarks")),
                _safe_csv_cell(r.get("recorded_at")),
            ])
        return buf.getvalue()
