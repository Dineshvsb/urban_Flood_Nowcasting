"""Phase 4 tests: GET /api/dashboard, GET /api/chart-data, CSV export, and interactive UI markup."""

from __future__ import annotations

from services.dashboard_service import _safe_csv_cell


def test_api_dashboard_payload_and_filters(client):
    resp = client.get("/api/dashboard?hours=24")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["success"] is True
    data = body["data"]
    assert "last_updated" in data
    kpis = data["kpis"]
    for key in (
        "current_rainfall_mm_hr",
        "drainage_water_level_cm",
        "flood_probability",
        "flood_risk_level",
        "monitoring_locations",
        "unresolved_alerts",
    ):
        assert key in kpis
    assert kpis["flood_risk_level"] == "critical"
    assert kpis["monitoring_locations"] == 4
    assert kpis["unresolved_alerts"] == 2
    assert len(data["recent_alerts"]) >= 1
    assert len(data["recent_activity"]) >= 1
    # Unauthenticated request redacts exact username
    assert data["recent_activity"][0]["actor"] == "operator"

    # Filtered by valid location & range
    filtered = client.get("/api/dashboard?location_id=1&start=2026-12-21T00:00:00&end=2026-12-22T23:59:59")
    assert filtered.status_code == 200
    assert filtered.get_json()["data"]["filters"]["location_id"] == 1

    # Invalid date range -> 400
    bad_range = client.get("/api/dashboard?start=2026-12-23T00:00:00&end=2026-12-21T00:00:00")
    assert bad_range.status_code == 400

    # Unknown location -> 404
    missing_loc = client.get("/api/dashboard?location_id=999")
    assert missing_loc.status_code == 404


def test_api_chart_data_all_four_datasets(client):
    resp = client.get("/api/chart-data?hours=24&location_id=1")
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert len(data["rainfall_history"]) >= 1
    assert set(data["flood_risk_distribution"].keys()) == {"critical", "high", "moderate", "low"}
    assert len(data["drainage_water_levels"]) >= 1
    assert len(data["location_probabilities"]) >= 1
    prob = data["location_probabilities"][0]
    assert prob["code"] == "ZONE-A1"
    assert prob["overflow_probability"] == 0.92
    assert prob["risk_level"] == "critical"


def test_api_chart_data_empty_db_has_no_hardcoded_values(client, fake_db):
    orig = fake_db.dispatch

    def empty_dispatch(sql, params):
        s = sql.lower()
        if "bucket_hour" in s:
            return None, [], 0, 0
        if "tracked_locations" in s:
            row = {"tracked_locations": 0, "critical_count": 0, "high_count": 0, "moderate_count": 0, "low_count": 0, "max_overflow_probability": 0}
            return row, [row], 0, 1
        if "overflow_probability" in s and "l.id as location_id" in s:
            return None, [], 0, 0
        return orig(sql, params)

    fake_db.dispatch = empty_dispatch
    resp = client.get("/api/chart-data?hours=24")
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["rainfall_history"] == []
    assert data["drainage_water_levels"] == []
    assert data["location_probabilities"] == []
    assert data["flood_risk_distribution"] == {"critical": 0, "high": 0, "moderate": 0, "low": 0}


def test_csv_export_and_formula_neutralization(client):
    assert _safe_csv_cell("=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
    assert _safe_csv_cell("+123") == "'+123"
    assert _safe_csv_cell("ZONE-A1") == "ZONE-A1"

    resp = client.get("/api/dashboard/export?location_id=1")
    assert resp.status_code == 200
    assert resp.mimetype == "text/csv"
    assert "attachment;" in resp.headers.get("Content-Disposition", "")
    text = resp.get_data(as_text=True)
    assert "zone_code,zone_name,district" in text
    assert "ZONE-A1" in text


def test_interactive_dashboard_page_contains_all_elements(client):
    with client.session_transaction() as sess:
        sess["user_id"] = 1
        sess["username"] = "admin_ops"
        sess["full_name"] = "Admin Operator"
        sess["role"] = "admin"

    resp = client.get("/dashboard")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # 6 KPI cards
    for el_id in ("kpiRainfall", "kpiDrainage", "kpiProbability", "kpiRiskLevel", "kpiLocations", "kpiAlerts"):
        assert el_id in html, f"Missing KPI card {el_id}"

    # 4 Interactive charts
    for canvas_id in ("rainfallHistoryChart", "floodRiskChart", "drainageLevelChart", "locationProbChart"):
        assert canvas_id in html, f"Missing chart canvas {canvas_id}"

    # Controls & panels
    for el_id in (
        "dashLocationFilter",
        "dashStartFilter",
        "dashEndFilter",
        "dashAutoRefreshToggle",
        "dashExportCsvBtn",
        "dashRefreshBtn",
        "dashLastUpdated",
        "dashAlertsList",
        "dashActivityList",
    ):
        assert el_id in html, f"Missing dashboard element {el_id}"
    assert "chart.js" in html.lower()
