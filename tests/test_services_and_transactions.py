"""Unit tests for coupling logic, alert deduplication, transaction rollback, and last-admin guard."""

from __future__ import annotations

import pytest

from services.admin_service import AdminService
from services.prediction_service import PredictionService
from utils.exceptions import ConflictError


def test_coupling_nowcast_low_vs_critical():
    location = {"id": 1, "impervious_ratio": 0.85, "critical_water_level_cm": 50.0, "elevation_m": 3.0}
    config = {
        "rainfall_weight": "0.55",
        "drainage_weight": "0.45",
        "alert_moderate_threshold": "0.40",
        "alert_high_threshold": "0.65",
        "alert_critical_threshold": "0.82",
        "active_model_version": "coupling-baseline-v1",
    }

    low = PredictionService.compute_coupling_nowcast(
        location,
        {"id": 1, "rainfall_mm_hr": 2.0, "rainfall_3h_mm": 5.0},
        {"id": 1, "water_level_cm": 8.0, "capacity_utilization_pct": 20.0, "blockage_pct": 0.0, "pump_status": "auto"},
        config,
        horizon_minutes=60,
    )
    assert low["risk_level"] == "low"
    assert 0.0 <= low["overflow_probability"] < 0.40
    assert low["confidence_score"] == 1.0

    crit = PredictionService.compute_coupling_nowcast(
        location,
        {"id": 2, "rainfall_mm_hr": 75.0, "rainfall_3h_mm": 150.0},
        {"id": 2, "water_level_cm": 46.0, "capacity_utilization_pct": 95.0, "blockage_pct": 60.0, "pump_status": "fault"},
        config,
        horizon_minutes=90,
    )
    assert crit["risk_level"] == "critical"
    assert crit["overflow_probability"] >= 0.82
    assert crit["predicted_water_depth_cm"] > 46.0


def test_prediction_alert_deduplication_within_cooldown(fake_db):
    fake_db.active_alert_exists_in_cooldown = True
    result = PredictionService(fake_db).run_nowcast(horizon_minutes=60, actor_id=1, req_meta={}, location_id=1)
    assert result["summary"]["predictions_created"] == 1
    assert result["summary"]["alerts_triggered"] == 0


def test_prediction_transaction_rolls_back_on_alert_error(fake_db):
    fake_db.fail_on_substring = "insert into flood_alerts"
    with pytest.raises(RuntimeError, match="Injected failure"):
        PredictionService(fake_db).run_nowcast(horizon_minutes=60, actor_id=1, req_meta={}, location_id=1)
    assert fake_db.rollbacks == 1
    assert fake_db.commits == 0


def test_cannot_demote_last_active_admin(fake_db):
    fake_db.active_admin_count = 1
    with pytest.raises(ConflictError, match="last active administrator"):
        AdminService(fake_db).update_user(1, {"role": "viewer"}, actor_id=1, req_meta={})
    assert fake_db.rollbacks == 1


def test_all_executed_queries_use_placeholders(fake_db):
    PredictionService(fake_db).run_nowcast(horizon_minutes=60, actor_id=1, req_meta={}, location_id=1)
    for sql, params in fake_db.executed:
        assert "drop table" not in sql.lower()
        assert "truncate " not in sql.lower()
        assert "delete from" not in sql.lower()
        if "%s" in sql:
            assert params is not None and len(params) > 0
