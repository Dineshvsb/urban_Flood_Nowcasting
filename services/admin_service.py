"""Administration service: stats, user/role/delete mgmt, table browser, config, logs, history, CSV/PDF reports."""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, timezone
from typing import Any

from database.connection import DatabaseManager
from database.migrate import inspect_database
from repositories.admin_repo import AdminRepository
from repositories.alert_repo import AlertRepository
from repositories.drainage_repo import DrainageRepository
from repositories.history_repo import FloodHistoryRepository
from repositories.location_repo import LocationRepository
from repositories.prediction_repo import PredictionRepository
from repositories.rainfall_repo import RainfallRepository
from repositories.user_repo import UserRepository
from services.auth_service import AuthService
from services.dashboard_service import _safe_csv_cell
from utils.exceptions import ConflictError, NotFoundError, ValidationError
from utils.pdf_report import build_tabular_pdf
from utils.validators import validate_config_value

ALLOWED_TABLES = frozenset(
    {"users", "locations", "rainfall_data", "drainage_data", "flood_predictions", "flood_alerts", "flood_history", "admin_logs"}
)
ALLOWED_REPORTS = frozenset({"rainfall", "drainage", "predictions", "alerts", "locations"})


class AdminService:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db
        self.users = UserRepository(db)
        self.admin = AdminRepository(db)
        self.history = FloodHistoryRepository(db)
        self.locations = LocationRepository(db)
        self.rainfall = RainfallRepository(db)
        self.drainage = DrainageRepository(db)
        self.predictions = PredictionRepository(db)
        self.alerts = AlertRepository(db)

    def get_stats(self) -> dict[str, Any]:
        stats = self.admin.get_system_statistics()
        cfg = self.admin.get_config_map()
        return {
            **stats,
            "active_model_version": cfg.get("active_model_version", "coupling-baseline-v1"),
            "ml_low_max_pct": int(float(cfg.get("ml_low_max_pct", 34))),
            "ml_medium_max_pct": int(float(cfg.get("ml_medium_max_pct", 69))),
        }

    def list_users(
        self,
        page: int,
        per_page: int,
        role: str | None = None,
        search: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        return self.users.list_users(page, per_page, role=role, search=search)

    def get_user(self, user_id: int) -> dict[str, Any]:
        user = self.users.get_by_id(user_id)
        if not user:
            raise NotFoundError(f"User {user_id} not found.")
        return user

    def create_user(
        self,
        username: str,
        email: str,
        password: str,
        full_name: str,
        role: str,
        actor_id: int | None,
        req_meta: dict[str, str | None],
    ) -> dict[str, Any]:
        password_hash = AuthService.hash_password(password)
        if self.users.exists_username_or_email(username, email):
            raise ConflictError("A user with that username or email already exists.")
        with self.db.transaction() as cur:
            new_id = self.users.create(username, email, password_hash, full_name, role, True, cursor=cur)
            self.admin.log_action(
                user_id=actor_id,
                action="user.create",
                entity_type="user",
                entity_id=new_id,
                details={"username": username, "role": role},
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
            created = self.users.get_by_id(new_id, cursor=cur)
        return created or {"id": new_id, "username": username, "email": email, "role": role}

    def update_user(
        self,
        user_id: int,
        fields: dict[str, Any],
        actor_id: int,
        req_meta: dict[str, str | None],
    ) -> dict[str, Any]:
        target = self.users.get_by_id(user_id)
        if not target:
            raise NotFoundError(f"User {user_id} not found.")
        if not fields:
            raise ValidationError("No updatable fields provided.")

        if user_id == actor_id and fields.get("is_active") is False:
            raise ValidationError("Administrators cannot deactivate their own account.")

        removing_admin = (
            target["role"] == "admin"
            and target["is_active"]
            and (fields.get("role", "admin") != "admin" or fields.get("is_active") is False)
        )
        with self.db.transaction() as cur:
            if removing_admin and self.users.count_active_admins(cursor=cur) <= 1:
                raise ConflictError("Cannot demote or deactivate the last active administrator.")
            self.users.update(user_id, fields, cursor=cur)
            self.admin.log_action(
                user_id=actor_id,
                action="user.update",
                entity_type="user",
                entity_id=user_id,
                details={"updated_fields": sorted(fields.keys())},
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
            updated = self.users.get_by_id(user_id, cursor=cur)
        return updated or target

    def delete_user(
        self,
        user_id: int,
        actor_id: int,
        req_meta: dict[str, str | None],
    ) -> dict[str, Any]:
        if user_id == actor_id:
            raise ValidationError("Administrators cannot delete their own account.")
        target = self.users.get_by_id(user_id)
        if not target:
            raise NotFoundError(f"User {user_id} not found.")
        with self.db.transaction() as cur:
            if target["role"] == "admin" and target["is_active"] and self.users.count_active_admins(cursor=cur) <= 1:
                raise ConflictError("Cannot delete the last active administrator.")
            self.users.delete(user_id, cursor=cur)
            self.admin.log_action(
                user_id=actor_id,
                action="user.delete",
                entity_type="user",
                entity_id=user_id,
                details={"username": target["username"], "role": target["role"]},
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
        return {"deleted": True, "id": user_id}

    def browse_records(self, table_name: str, page: int, per_page: int) -> dict[str, Any]:
        if table_name not in ALLOWED_TABLES:
            raise ValidationError(
                f"Invalid table '{table_name}'.",
                details={"allowed_tables": sorted(ALLOWED_TABLES)},
            )
        items, total, columns = self.admin.browse_table_records(table_name, page, per_page)
        return {"table": table_name, "columns": columns, "rows": items, "total": total}

    def list_config(self) -> list[dict[str, Any]]:
        return self.admin.get_all_config()

    def update_config(
        self,
        config_key: str,
        raw_value: Any,
        actor_id: int,
        req_meta: dict[str, str | None],
    ) -> dict[str, Any]:
        existing = self.admin.get_config_item(config_key)
        if not existing:
            raise NotFoundError(f"Configuration key '{config_key}' not found.")
        normalized = validate_config_value(raw_value, existing["value_type"])
        with self.db.transaction() as cur:
            self.admin.update_config(config_key, normalized, updated_by=actor_id, cursor=cur)
            self.admin.log_action(
                user_id=actor_id,
                action="config.update",
                entity_type="system_config",
                entity_id=config_key,
                details={"old_value": existing["config_value"], "new_value": normalized},
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
            updated = self.admin.get_config_item(config_key, cursor=cur)
        return updated or {**existing, "config_value": normalized}

    def list_logs(
        self,
        page: int,
        per_page: int,
        action: str | None = None,
        entity_type: str | None = None,
        user_id: int | None = None,
        status: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        return self.admin.list_logs(
            page, per_page, action=action, entity_type=entity_type, user_id=user_id, status=status
        )

    def list_history(
        self,
        page: int,
        per_page: int,
        location_id: int | None = None,
        severity: str | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        if start_date and end_date and start_date > end_date:
            raise ValidationError("start_date must be <= end_date.")
        return self.history.list_events(
            page, per_page, location_id=location_id, severity=severity, start_date=start_date, end_date=end_date
        )

    def create_history_event(
        self,
        payload: dict[str, Any],
        actor_id: int | None,
        req_meta: dict[str, str | None],
    ) -> dict[str, Any]:
        if not self.locations.get_by_id(payload["location_id"]):
            raise NotFoundError(f"Location {payload['location_id']} not found.")
        with self.db.transaction() as cur:
            new_id = self.history.create(payload, created_by=actor_id, cursor=cur)
            self.admin.log_action(
                user_id=actor_id,
                action="history.create",
                entity_type="flood_history",
                entity_id=new_id,
                details={"location_id": payload["location_id"], "severity": payload["severity"]},
                ip_address=req_meta.get("ip_address"),
                user_agent=req_meta.get("user_agent"),
                cursor=cur,
            )
            created = self.history.get_by_id(new_id, cursor=cur)
        return created or {"id": new_id}

    def generate_report(
        self,
        report_type: str,
        fmt: str,
        actor_id: int,
        req_meta: dict[str, str | None],
        location_id: int | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> tuple[bytes, str, str]:
        """Generate real MySQL-backed CSV or PDF report and record audit log entry."""
        rtype = report_type.strip().lower()
        out_fmt = fmt.strip().lower()
        if rtype not in ALLOWED_REPORTS:
            raise ValidationError(f"Unsupported report type '{report_type}'.", details={"allowed": sorted(ALLOWED_REPORTS)})
        if out_fmt not in {"csv", "pdf"}:
            raise ValidationError("format must be 'csv' or 'pdf'.")
        if start and end and start > end:
            raise ValidationError("start datetime must be <= end datetime.")

        if rtype == "rainfall":
            title = "Rainfall Monitoring Report"
            headers = ["ID", "Code", "Location", "Rate (mm/h)", "24h (mm)", "Source", "Remarks", "Recorded At"]
            raw = self.rainfall.list_for_export(location_id=location_id, start=start, end=end)
            rows = [
                [r.get("id"), r.get("location_code"), r.get("location_name"), r.get("rainfall_mm_hr"),
                 r.get("rainfall_24h_mm"), r.get("source"), r.get("remarks"), r.get("recorded_at")]
                for r in raw
            ]
        elif rtype == "drainage":
            title = "Drainage Network Report"
            headers = ["ID", "Code", "Level (cm)", "Flow (L/s)", "Load %", "Block %", "Block Status", "Pump", "Recorded At"]
            raw = self.drainage.list_for_export(location_id=location_id, start=start, end=end)
            rows = [
                [r.get("id"), r.get("location_code"), r.get("water_level_cm"), r.get("flow_rate_lps"),
                 r.get("capacity_utilization_pct"), r.get("blockage_pct"), r.get("blockage_status"),
                 r.get("pump_status"), r.get("recorded_at")]
                for r in raw
            ]
        elif rtype == "predictions":
            title = "Flood Prediction History Report"
            headers = ["ID", "Code", "Horizon (m)", "Prob %", "Risk", "Pred Depth (cm)", "Model", "Created At"]
            raw = self.predictions.list_for_export(location_id=location_id)
            rows = [
                [r.get("id"), r.get("location_code"), r.get("horizon_minutes"),
                 round(float(r.get("overflow_probability") or 0.0) * 100.0, 1),
                 r.get("risk_level"), r.get("predicted_water_depth_cm"),
                 r.get("model_version"), r.get("created_at")]
                for r in raw
            ]
        elif rtype == "alerts":
            title = "Flood Alert History Report"
            headers = ["ID", "Code", "Alert Type", "Severity", "Status", "Title", "Triggered At"]
            raw = self.alerts.list_for_export(location_id=location_id)
            rows = [
                [r.get("id"), r.get("location_code"), r.get("alert_type"), r.get("severity"),
                 r.get("status"), r.get("title"), r.get("triggered_at")]
                for r in raw
            ]
        else:
            title = "Location Summary Report"
            headers = ["Code", "Name", "District", "Capacity (L/s)", "Rain #", "Drain #", "Pred #", "Unres. Alerts", "Latest %", "Status"]
            raw = self.admin.get_location_summary_report()
            rows = [
                [r.get("code"), r.get("name"), r.get("district"), r.get("drainage_capacity_lps"),
                 r.get("rainfall_count"), r.get("drainage_count"), r.get("prediction_count"),
                 r.get("unresolved_alerts"), r.get("latest_prob_pct"), r.get("status")]
                for r in raw
            ]

        self.admin.log_action(
            user_id=actor_id,
            action="report.export",
            entity_type="report",
            entity_id=rtype,
            details={"format": out_fmt, "row_count": len(rows), "location_id": location_id},
            ip_address=req_meta.get("ip_address"),
            user_agent=req_meta.get("user_agent"),
        )

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        filename = f"{rtype}_report_{stamp}.{out_fmt}"
        if out_fmt == "csv":
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(headers)
            for row in rows:
                writer.writerow([_safe_csv_cell(v) for v in row])
            return buf.getvalue().encode("utf-8"), "text/csv; charset=utf-8", filename

        subtitle = f"Source: urban_flood_db | Location Filter: {location_id or 'All Zones'} | Format: PDF 1.4"
        pdf_bytes = build_tabular_pdf(title, subtitle, headers, rows)
        return pdf_bytes, "application/pdf", filename

    def get_db_status(self) -> dict[str, Any]:
        return inspect_database(self.db)
