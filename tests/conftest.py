"""Pytest fixtures providing a transactional fake DatabaseManager for unit/API testing."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime
from typing import Any

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from utils.security import generate_auth_token


class FakeCursor:
    """Tracks parameterized SQL executions, results, and lastrowid for test verification."""

    def __init__(self, db: "FakeDatabaseManager") -> None:
        self.db = db
        self._result_one: dict[str, Any] | None = None
        self._result_all: list[dict[str, Any]] = []
        self.lastrowid: int = 0
        self.rowcount: int = 1

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        self.db.executed.append((sql.strip(), params))
        self._result_one, self._result_all, self.lastrowid, self.rowcount = self.db.dispatch(sql, params)

    def executemany(self, sql: str, seq: list[tuple[Any, ...]]) -> None:
        self.db.executed.append((sql.strip(), seq))
        self.rowcount = len(seq)
        self.lastrowid = self.db.next_id()

    def fetchone(self) -> dict[str, Any] | None:
        return self._result_one

    def fetchall(self) -> list[dict[str, Any]]:
        return list(self._result_all)

    def close(self) -> None:
        pass


class FakeDatabaseManager:
    """In-memory mock matching DatabaseManager's interface and transaction semantics."""

    def __init__(self) -> None:
        self.db_name = "urban_flood_db"
        self.executed: list[tuple[str, Any]] = []
        self.commits: int = 0
        self.rollbacks: int = 0
        self.fail_on_substring: str | None = None
        self.connected: bool = True
        self._seq = 100

        now = datetime(2026, 12, 22, 16, 0, 0)
        self.admin_user = {
            "id": 1,
            "username": "admin_ops",
            "email": "admin@example.org",
            "full_name": "Admin Operator",
            "role": "admin",
            "is_active": 1,
            "last_login_at": now,
            "created_at": now,
            "updated_at": now,
            "password_hash": generate_password_hash("StrongPass!123"),
        }
        self.location_row = {
            "id": 1,
            "code": "ZONE-A1",
            "name": "Central Business District",
            "district": "Core Metro",
            "latitude": 13.0827,
            "longitude": 80.2707,
            "elevation_m": 6.2,
            "impervious_ratio": 0.88,
            "drainage_capacity_lps": 1400.0,
            "warning_water_level_cm": 25.0,
            "critical_water_level_cm": 50.0,
            "population_exposed": 48000,
            "is_active": 1,
            "created_at": now,
            "updated_at": now,
        }
        self.rainfall_row = {
            "id": 10,
            "location_id": 1,
            "location_code": "ZONE-A1",
            "location_name": "Central Business District",
            "rainfall_mm_hr": 58.0,
            "rainfall_1h_mm": 55.0,
            "rainfall_3h_mm": 110.0,
            "rainfall_24h_mm": 180.0,
            "duration_min": 60,
            "source": "sensor",
            "remarks": "Automated tipping bucket",
            "recorded_at": now,
            "created_by": 1,
            "created_at": now,
        }
        self.drainage_row = {
            "id": 20,
            "location_id": 1,
            "location_code": "ZONE-A1",
            "location_name": "Central Business District",
            "drainage_capacity_lps": 1400.0,
            "warning_water_level_cm": 25.0,
            "critical_water_level_cm": 50.0,
            "water_level_cm": 44.0,
            "flow_rate_lps": 1260.0,
            "capacity_utilization_pct": 90.0,
            "blockage_pct": 45.0,
            "blockage_status": "partial",
            "pump_status": "active",
            "sensor_status": "online",
            "remarks": "Heavy inflow near gate 2",
            "recorded_at": now,
            "created_by": 1,
            "created_at": now,
        }
        self.weather_row = {
            "id": 30,
            "location_id": 1,
            "location_code": "ZONE-A1",
            "location_name": "Central Business District",
            "temperature_c": 26.2,
            "humidity_pct": 89.0,
            "pressure_hpa": 1002.1,
            "wind_speed_kmh": 18.5,
            "wind_direction_deg": 215,
            "cloud_cover_pct": 95.0,
            "condition_text": "Heavy rain",
            "source": "sensor",
            "observed_at": now,
            "created_at": now,
        }
        self.prediction_row = {
            "id": 40,
            "location_id": 1,
            "location_code": "ZONE-A1",
            "location_name": "Central Business District",
            "rainfall_data_id": 10,
            "drainage_data_id": 20,
            "horizon_minutes": 60,
            "runoff_index": 1.1325,
            "coupling_score": 0.92,
            "predicted_water_depth_cm": 72.5,
            "overflow_probability": 0.92,
            "risk_level": "critical",
            "model_version": "coupling-baseline-v1",
            "confidence_score": 1.0,
            "features_json": {"rainfall_mm_hr": 58.0},
            "predicted_for": now,
            "created_by": 1,
            "created_at": now,
        }
        self.alert_row = {
            "id": 50,
            "location_id": 1,
            "location_code": "ZONE-A1",
            "location_name": "Central Business District",
            "prediction_id": 40,
            "rainfall_data_id": 10,
            "drainage_data_id": 20,
            "alert_type": "high_flood_probability",
            "severity": "emergency",
            "title": "Emergency Flood Risk: Central Business District",
            "message": "Nowcast exceeds critical threshold.",
            "trigger_reason": "Predicted overflow probability 92.0% exceeded High threshold (>69%).",
            "status": "active",
            "triggered_at": now,
            "acknowledged_by": None,
            "acknowledged_at": None,
            "resolved_by": None,
            "resolved_at": None,
            "resolution_note": None,
            "created_at": now,
            "updated_at": now,
        }
        self.history_row = {
            "id": 60,
            "location_id": 1,
            "location_code": "ZONE-A1",
            "location_name": "Central Business District",
            "event_date": date(2025, 11, 14),
            "peak_rainfall_mm_hr": 74.0,
            "total_rainfall_mm": 210.0,
            "peak_water_depth_cm": 85.0,
            "duration_minutes": 240,
            "severity": "severe",
            "affected_area_sqkm": 4.2,
            "casualties": 0,
            "damage_estimate_usd": 450000.0,
            "notes": "Lowland drainage surcharge during storm band.",
            "source": "city_archive",
            "created_by": 1,
            "created_at": now,
        }
        self.config_rows = [
            {"config_key": "rainfall_weight", "config_value": "0.55", "value_type": "float", "description": "rain weight", "updated_by": None, "updated_at": now},
            {"config_key": "drainage_weight", "config_value": "0.45", "value_type": "float", "description": "drain weight", "updated_by": None, "updated_at": now},
            {"config_key": "alert_moderate_threshold", "config_value": "0.40", "value_type": "float", "description": "mod", "updated_by": None, "updated_at": now},
            {"config_key": "alert_high_threshold", "config_value": "0.65", "value_type": "float", "description": "high", "updated_by": None, "updated_at": now},
            {"config_key": "alert_critical_threshold", "config_value": "0.82", "value_type": "float", "description": "crit", "updated_by": None, "updated_at": now},
            {"config_key": "drainage_critical_utilization_pct", "config_value": "85.0", "value_type": "float", "description": "util", "updated_by": None, "updated_at": now},
            {"config_key": "drainage_critical_blockage_pct", "config_value": "50.0", "value_type": "float", "description": "block", "updated_by": None, "updated_at": now},
            {"config_key": "alert_cooldown_minutes", "config_value": "30", "value_type": "int", "description": "cool", "updated_by": None, "updated_at": now},
            {"config_key": "active_model_version", "config_value": "coupling-baseline-v1", "value_type": "string", "description": "ver", "updated_by": None, "updated_at": now},
        ]
        self.log_row = {
            "id": 70,
            "user_id": 1,
            "username": "admin_ops",
            "action": "location.create",
            "entity_type": "location",
            "entity_id": "1",
            "details_json": {"code": "ZONE-A1"},
            "ip_address": "127.0.0.1",
            "user_agent": "pytest",
            "status": "success",
            "created_at": now,
        }
        self.duplicate_location_code: bool = False
        self.active_alert_exists_in_cooldown: bool = False
        self.active_admin_count: int = 1

    def next_id(self) -> int:
        self._seq += 1
        return self._seq

    def ping(self) -> dict[str, Any]:
        if self.connected:
            return {"connected": True, "database": self.db_name, "mysql_version": "8.0.40"}
        return {"connected": False, "database": self.db_name, "error": "Database unreachable", "errno": 1045}

    @contextmanager
    def cursor(self, dictionary: bool = True):
        cur = FakeCursor(self)
        try:
            yield cur
        finally:
            cur.close()

    @contextmanager
    def transaction(self, dictionary: bool = True):
        cur = FakeCursor(self)
        try:
            yield cur
            self.commits += 1
        except Exception:
            self.rollbacks += 1
            raise
        finally:
            cur.close()

    def open_raw_connection(self, include_database: bool = True):
        raise RuntimeError("Raw connection not used in unit tests.")

    def dispatch(self, sql: str, params: tuple[Any, ...]):
        s = " ".join(sql.lower().split())
        if self.fail_on_substring and self.fail_on_substring in s:
            raise RuntimeError(f"Injected failure on {self.fail_on_substring}")

        if "total_users" in s and "rainfall_records" in s:
            row = {
                "total_users": 5, "active_users": 4, "total_locations": 4, "active_locations": 4,
                "rainfall_records": 48, "drainage_records": 48, "flood_predictions": 16,
                "unresolved_alerts": 2, "flood_history_records": 6, "audit_log_records": 30,
            }
            return row, [row], 0, 1
        if "rainfall_count" in s and "drainage_count" in s:
            row = {
                "code": "CBE-GDP", "name": "Gandhipuram, Coimbatore", "district": "Central Coimbatore",
                "latitude": 11.0183, "longitude": 76.9725, "drainage_capacity_lps": 1450.0,
                "rainfall_count": 12, "drainage_count": 12, "prediction_count": 4,
                "unresolved_alerts": 1, "latest_prob_pct": 85.0, "status": "Active",
            }
            return row, [row], 0, 1
        if "active_locations" in s:
            row = {
                "active_locations": 4, "active_alerts": 1, "unresolved_alerts": 2,
                "emergency_alerts": 1, "warning_alerts": 1, "watch_alerts": 0,
                "advisory_alerts": 0, "historical_events": 12, "active_users": 3,
            }
            return row, [row], 0, 1
        if "tracked_locations" in s:
            row = {"tracked_locations": 4, "critical_count": 1, "high_count": 1, "moderate_count": 1, "low_count": 1, "max_overflow_probability": 0.92}
            return row, [row], 0, 1
        if "count(*) as unresolved_alerts" in s:
            row = {"unresolved_alerts": 2, "active_alerts": 1, "emergency_alerts": 1, "warning_alerts": 1}
            return row, [row], 0, 1
        if s.startswith("select count(*)"):
            if "role = 'admin' and is_active = 1" in s:
                return {"cnt": self.active_admin_count}, [], 0, 1
            return {"cnt": 1}, [], 0, 1

        if s.startswith("insert into") or s.startswith("delete from"):
            return None, [], self.next_id() if s.startswith("insert into") else 0, 1

        if s.startswith("update "):
            return None, [], 0, 1

        # Auth / users
        if "from users where username = %s or email = %s" in s:
            if "select id from users" in s:
                if params and params[0] in ("admin_ops",):
                    return {"id": 1}, [{"id": 1}], 0, 1
                return None, [], 0, 0
            if params and params[0] in ("admin_ops", "admin@example.org"):
                return dict(self.admin_user), [dict(self.admin_user)], 0, 1
            return None, [], 0, 0
        if "from users where id = %s" in s:
            safe = {k: v for k, v in self.admin_user.items() if k != "password_hash"}
            if params == (1,):
                return safe, [safe], 0, 1
            if params == (2,):
                other = {**safe, "id": 2, "username": "viewer_two", "email": "viewer2@example.org", "full_name": "Viewer Two", "role": "viewer"}
                return other, [other], 0, 1
            if params and isinstance(params[0], int) and params[0] > 100:
                new_user = {
                    "id": params[0], "username": "new_viewer", "email": "new@example.org",
                    "full_name": "New Viewer", "role": "viewer", "is_active": 1,
                    "last_login_at": None, "created_at": safe["created_at"], "updated_at": safe["updated_at"],
                }
                return new_user, [new_user], 0, 1
            return None, [], 0, 0
        if "from users" in s:
            safe = {k: v for k, v in self.admin_user.items() if k != "password_hash"}
            return safe, [safe], 0, 1

        # Config
        if "from system_config where config_key = %s" in s:
            key = params[0] if params else ""
            match = next((r for r in self.config_rows if r["config_key"] == key), None)
            return match, [match] if match else [], 0, 1 if match else 0
        if "from system_config" in s:
            return self.config_rows[0], list(self.config_rows), 0, len(self.config_rows)

        # Locations
        if "from locations where code = %s" in s:
            return (self.location_row, [self.location_row], 0, 1) if self.duplicate_location_code else (None, [], 0, 0)
        if "from locations where id = %s" in s:
            return (self.location_row, [self.location_row], 0, 1) if params == (1,) else (None, [], 0, 0)
        if "from locations" in s and "left join" not in s:
            return self.location_row, [self.location_row], 0, 1

        # Dashboard queries
        if "avg_rainfall_mm_hr_1h" in s:
            row = {"avg_rainfall_mm_hr_1h": 34.5, "max_rainfall_mm_hr_1h": 58.0, "avg_drainage_utilization_pct": 72.0, "max_water_level_cm": 44.0}
            return row, [row], 0, 1
        if "active_alert_count" in s:
            snap = {
                **self.location_row,
                "rainfall_mm_hr": 58.0, "water_level_cm": 44.0, "capacity_utilization_pct": 90.0,
                "blockage_pct": 45.0, "pump_status": "active", "sensor_status": "online",
                "overflow_probability": 0.92, "risk_level": "critical",
                "predicted_water_depth_cm": 72.5, "active_alert_count": 1,
                "rainfall_recorded_at": self.rainfall_row["recorded_at"],
                "drainage_recorded_at": self.drainage_row["recorded_at"],
            }
            return snap, [snap], 0, 1
        if "l.id as location_id, l.code, l.name" in s and "overflow_probability" in s:
            row = {
                "location_id": 1, "code": "ZONE-A1", "name": "Central Business District",
                "overflow_probability": 0.92, "risk_level": "critical",
                "predicted_water_depth_cm": 72.5, "coupling_score": 0.92,
                "predicted_for": self.prediction_row["predicted_for"],
            }
            return row, [row], 0, 1
        if "bucket_hour" in s:
            row = {
                "bucket_hour": "2026-12-22 15:00:00",
                "avg_rainfall_mm_hr": 40.0, "max_rainfall_mm_hr": 58.0, "samples": 4,
                "avg_water_level_cm": 35.0, "max_water_level_cm": 44.0,
                "avg_utilization_pct": 78.0, "max_blockage_pct": 45.0,
                "avg_overflow_probability": 0.72, "max_overflow_probability": 0.92,
                "avg_coupling_score": 0.78,
            }
            return row, [row], 0, 1

        if "avg(rainfall_mm_hr) as avg_mm" in s or "sum(rainfall_mm_hr) as total_mm" in s:
            row = {"label": "2026-12-22", "avg_mm": 32.0, "max_mm": 58.0, "total_mm": 120.0, "samples": 4}
            return row, [row], 0, 1
        if "coalesce(avg(r.rainfall_mm_hr), 0) as avg_mm" in s:
            row = {"location_id": 1, "code": "ZONE-A1", "name": "Central Business District", "avg_mm": 32.0, "max_mm": 58.0, "samples": 4}
            return row, [row], 0, 1
        if "avg(flow_rate_lps) as avg_flow_rate_lps" in s:
            row = {"label": "2026-12-22 15:00:00", "avg_water_level_cm": 38.0, "avg_flow_rate_lps": 920.0, "avg_utilization_pct": 66.0, "max_blockage_pct": 30.0}
            return row, [row], 0, 1
        # Rainfall
        if "sample_count" in s:
            row = {"sample_count": 6, "avg_mm_hr": 32.1, "max_mm_hr": 58.0, "min_mm_hr": 10.0, "peak_24h_mm": 180.0}
            return row, [row], 0, 1
        if "from rainfall_data" in s:
            return self.rainfall_row, [self.rainfall_row], 0, 1

        # Drainage
        if "from drainage_data" in s:
            return self.drainage_row, [self.drainage_row], 0, 1

        # Weather
        if "from weather_observations" in s:
            return self.weather_row, [self.weather_row], 0, 1

        # Predictions
        if "from flood_predictions" in s:
            return self.prediction_row, [self.prediction_row], 0, 1

        # Alerts & notifications
        if "from flood_alerts" in s and "alert_type = %s" in s and "limit 1" in s:
            if self.active_alert_exists_in_cooldown:
                return self.alert_row, [self.alert_row], 0, 1
            return None, [], 0, 0
        if "from flood_alerts" in s and "triggered_at >= (utc_timestamp()" in s:
            if self.active_alert_exists_in_cooldown:
                return self.alert_row, [self.alert_row], 0, 1
            return None, [], 0, 0
        if "from flood_alerts" in s:
            return self.alert_row, [self.alert_row], 0, 1
        if "from alert_notifications" in s:
            notif = {
                "id": 80, "alert_id": 50, "channel": "dashboard", "delivery_status": "sent",
                "is_read": 0, "read_at": None, "sent_at": self.alert_row["triggered_at"],
                "created_at": self.alert_row["triggered_at"],
                "title": self.alert_row["title"], "severity": "emergency",
                "alert_type": "high_flood_probability", "alert_status": "active",
                "location_code": "ZONE-A1", "location_name": "Central Business District",
            }
            return notif, [notif], 0, 1

        # History & admin logs
        if "from flood_history" in s:
            return self.history_row, [self.history_row], 0, 1
        if "from admin_logs" in s:
            return self.log_row, [self.log_row], 0, 1

        return None, [], 0, 0


@pytest.fixture()
def fake_db() -> FakeDatabaseManager:
    return FakeDatabaseManager()


@pytest.fixture()
def app(fake_db: FakeDatabaseManager):
    return create_app(env_name="testing", db_manager=fake_db)


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def auth_headers(app):
    def _make(role: str = "admin", user_id: int = 1, username: str = "admin_ops") -> dict[str, str]:
        with app.app_context():
            token = generate_auth_token({"id": user_id, "username": username, "role": role})
        return {"Authorization": f"Bearer {token}"}

    return _make
