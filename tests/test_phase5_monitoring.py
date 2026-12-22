"""Phase 5 tests: Rainfall & Drainage CRUD, search/sort/export/charts, condition classification, Open-Meteo sync."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from services.drainage_service import classify_drainage_condition
from services.rainfall_service import RainfallService
from services.weather_service import WeatherService


def test_drainage_condition_classification_thresholds():
    thresholds = {
        "warning_utilization_pct": 65.0,
        "critical_utilization_pct": 85.0,
        "warning_blockage_pct": 30.0,
        "blocked_pct": 70.0,
    }
    base = {
        "blockage_pct": 5.0, "blockage_status": "clear",
        "capacity_utilization_pct": 30.0, "water_level_cm": 12.0,
        "warning_water_level_cm": 25.0, "critical_water_level_cm": 50.0,
        "pump_status": "auto", "sensor_status": "online",
    }
    assert classify_drainage_condition(base, thresholds) == "normal"
    assert classify_drainage_condition({**base, "capacity_utilization_pct": 70.0}, thresholds) == "warning"
    assert classify_drainage_condition({**base, "water_level_cm": 52.0}, thresholds) == "critical"
    assert classify_drainage_condition({**base, "pump_status": "fault"}, thresholds) == "critical"
    assert classify_drainage_condition({**base, "blockage_pct": 75.0}, thresholds) == "blocked"
    assert classify_drainage_condition({**base, "blockage_status": "blocked"}, thresholds) == "blocked"


def test_rainfall_crud_charts_export_and_rbac(client, auth_headers):
    op = auth_headers(role="operator")
    admin = auth_headers(role="admin")

    # List with search/sort/filter
    lst = client.get("/api/v1/rainfall?q=ZONE&sort_by=rainfall_mm_hr&sort_dir=asc&page=1&per_page=10")
    assert lst.status_code == 200
    assert lst.get_json()["data"][0]["data_origin"] == "telemetry"

    # Create using rainfall_mm alias + remarks
    created = client.post(
        "/api/v1/rainfall",
        json={"location_id": 1, "rainfall_mm": 19.5, "source": "manual", "remarks": "Gauge check"},
        headers=op,
    )
    assert created.status_code == 201

    # Update
    upd = client.put(
        "/api/v1/rainfall/10",
        json={"rainfall_mm_hr": 24.0, "remarks": "Adjusted after calibration"},
        headers=op,
    )
    assert upd.status_code == 200

    # Delete RBAC: operator forbidden, admin allowed
    assert client.delete("/api/v1/rainfall/10", headers=op).status_code == 403
    assert client.delete("/api/v1/rainfall/10", headers=admin).status_code == 200

    # 4 charts endpoint
    charts = client.get("/api/v1/rainfall/charts")
    assert charts.status_code == 200
    cdata = charts.get_json()["data"]
    assert set(cdata.keys()) == {"hourly", "daily", "weekly", "location_comparison"}

    # CSV export
    csv_resp = client.get("/api/v1/rainfall/export?source=sensor")
    assert csv_resp.status_code == 200
    assert csv_resp.mimetype == "text/csv"
    assert "data_origin" in csv_resp.get_data(as_text=True)

    # Open-Meteo sync disabled safely by default in testing config
    sync_resp = client.post("/api/v1/rainfall/sync-open-meteo", json={}, headers=op)
    assert sync_resp.status_code == 200
    assert sync_resp.get_json()["data"]["mode"] == "disabled"


def test_open_meteo_rainfall_sync_tags_live_api(fake_db):
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {
        "current": {"precipitation": 14.2, "rain": 14.2},
        "hourly": {"precipitation": [2.0, 5.0, 8.0, 14.2]},
    }
    ws = WeatherService(fake_db, external_enabled=True, request_timeout=5)
    with patch("services.weather_service.requests.get", return_value=mock_resp):
        res = RainfallService(fake_db).sync_from_open_meteo(ws, actor_id=1, location_id=1)
    assert res["mode"] == "live_api"
    assert res["synced"] == 1
    inserts = [p for sql, p in fake_db.executed if sql.lower().startswith("insert into rainfall_data")]
    assert inserts[-1][6] == "api"  # source column clearly tagged as live API


def test_drainage_crud_charts_export_and_rbac(client, auth_headers):
    op = auth_headers(role="operator")
    admin = auth_headers(role="admin")

    lst = client.get("/api/v1/drainage?condition=critical&sort_by=water_level_cm&sort_dir=desc")
    assert lst.status_code == 200
    assert lst.get_json()["data"][0]["condition"] == "critical"

    created = client.post(
        "/api/v1/drainage",
        json={"location_id": 1, "water_level_cm": 33.0, "flow_rate_lps": 700.0, "blockage_pct": 35.0, "remarks": "Silt"},
        headers=op,
    )
    assert created.status_code == 201

    upd = client.put(
        "/api/v1/drainage/20",
        json={"flow_rate_lps": 840.0, "blockage_pct": 75.0},
        headers=op,
    )
    assert upd.status_code == 200

    assert client.delete("/api/v1/drainage/20", headers=op).status_code == 403
    assert client.delete("/api/v1/drainage/20", headers=admin).status_code == 200

    charts = client.get("/api/v1/drainage/charts")
    assert charts.status_code == 200
    cdata = charts.get_json()["data"]
    assert set(cdata.keys()) == {"thresholds", "history", "location_comparison", "condition_counts"}
    assert set(cdata["condition_counts"].keys()) == {"normal", "warning", "critical", "blocked"}

    csv_resp = client.get("/api/v1/drainage/export")
    assert csv_resp.status_code == 200
    assert "blockage_status,condition" in csv_resp.get_data(as_text=True)


def test_monitoring_pages_render_all_visual_components(client):
    with client.session_transaction() as sess:
        sess["user_id"] = 1
        sess["username"] = "admin_ops"
        sess["full_name"] = "Admin Operator"
        sess["role"] = "admin"

    r_html = client.get("/rainfall").get_data(as_text=True)
    for eid in ("rainHourlyChart", "rainDailyChart", "rainWeeklyChart", "rainCompareChart", "rainSyncBtn", "rainAddBtn", "rainExportBtn", "rainSearch"):
        assert eid in r_html, f"Missing {eid} on /rainfall"
    assert "Live API (Open-Meteo)" in r_html
    assert "Simulated" in r_html

    d_html = client.get("/drainage").get_data(as_text=True)
    for eid in ("drainGaugesGrid", "drainHistoryChart", "drainCompareChart", "condNormalCount", "condWarningCount", "condCriticalCount", "condBlockedCount", "drainExportBtn"):
        assert eid in d_html, f"Missing {eid} on /drainage"
