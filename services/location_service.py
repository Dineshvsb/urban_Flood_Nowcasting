"""Location (monitoring zone) service."""

from __future__ import annotations

from typing import Any

from database.connection import DatabaseManager
from repositories.admin_repo import AdminRepository
from repositories.alert_repo import AlertRepository
from repositories.drainage_repo import DrainageRepository
from repositories.location_repo import LocationRepository
from repositories.prediction_repo import PredictionRepository
from repositories.rainfall_repo import RainfallRepository
from utils.exceptions import ConflictError, NotFoundError, ValidationError


class LocationService:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db
        self.locations = LocationRepository(db)
        self.rainfall = RainfallRepository(db)
        self.drainage = DrainageRepository(db)
        self.predictions = PredictionRepository(db)
        self.alerts = AlertRepository(db)
        self.admin = AdminRepository(db)

    def list_locations(
        self,
        page: int,
        per_page: int,
        district: str | None = None,
        is_active: bool | None = None,
        search: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        return self.locations.list_locations(page, per_page, district=district, is_active=is_active, search=search)

    def get_location_detail(self, location_id: int) -> dict[str, Any]:
        location = self.locations.get_by_id(location_id)
        if not location:
            raise NotFoundError(f"Location {location_id} not found.")
        alerts, _ = self.alerts.list_alerts(1, 10, location_id=location_id)
        return {
            **location,
            "latest_rainfall": self.rainfall.get_latest_for_location(location_id),
            "latest_drainage": self.drainage.get_latest_for_location(location_id),
            "latest_prediction": self.predictions.get_latest_for_location(location_id),
            "related_alerts": alerts,
        }

    def create_location(
        self,
        payload: dict[str, Any],
        actor_id: int | None,
        req_meta: dict[str, str | None],
    ) -> dict[str, Any]:
        if payload["critical_water_level_cm"] < payload["warning_water_level_cm"]:
            raise ValidationError(
                "critical_water_level_cm must be >= warning_water_level_cm.",
                details={"field": "critical_water_level_cm"},
            )
        if self.locations.get_by_code(payload["code"]):
            raise ConflictError(f"Location code '{payload['code']}' already exists.")

        with self.db.transaction() as cur:
            new_id = self.locations.create(payload, cursor=cur)
            self.admin.log_action(
                user_id=actor_id,
                action="location.create",
                entity_type="location",
                entity_id=new_id,
                details={"code": payload["code"], "name": payload["name"]},
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
            created = self.locations.get_by_id(new_id, cursor=cur)
        return created or {"id": new_id}

    def update_location(
        self,
        location_id: int,
        fields: dict[str, Any],
        actor_id: int | None,
        req_meta: dict[str, str | None],
    ) -> dict[str, Any]:
        existing = self.locations.get_by_id(location_id)
        if not existing:
            raise NotFoundError(f"Location {location_id} not found.")

        warn = float(fields.get("warning_water_level_cm", existing["warning_water_level_cm"]))
        crit = float(fields.get("critical_water_level_cm", existing["critical_water_level_cm"]))
        if crit < warn:
            raise ValidationError(
                "critical_water_level_cm must be >= warning_water_level_cm.",
                details={"field": "critical_water_level_cm"},
            )
        if not fields:
            raise ValidationError("No updatable fields provided.")

        with self.db.transaction() as cur:
            self.locations.update(location_id, fields, cursor=cur)
            self.admin.log_action(
                user_id=actor_id,
                action="location.update",
                entity_type="location",
                entity_id=location_id,
                details={"updated_fields": sorted(fields.keys())},
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
            updated = self.locations.get_by_id(location_id, cursor=cur)
        return updated or existing

    def deactivate_location(
        self,
        location_id: int,
        actor_id: int | None,
        req_meta: dict[str, str | None],
    ) -> dict[str, Any]:
        existing = self.locations.get_by_id(location_id)
        if not existing:
            raise NotFoundError(f"Location {location_id} not found.")
        with self.db.transaction() as cur:
            self.locations.deactivate(location_id, cursor=cur)
            self.admin.log_action(
                user_id=actor_id,
                action="location.deactivate",
                entity_type="location",
                entity_id=location_id,
                details={"code": existing["code"]},
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
            updated = self.locations.get_by_id(location_id, cursor=cur)
        return updated or {**existing, "is_active": 0}
