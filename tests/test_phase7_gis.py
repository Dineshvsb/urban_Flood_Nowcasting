"""Phase 7 tests: Coimbatore GIS locations, dynamic marker colours, filters, details panel & route."""

from __future__ import annotations

from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "database" / "migrations"


def test_coimbatore_migration_preserves_existing_records():
    sql = (MIGRATIONS_DIR / "005_coimbatore_locations.sql").read_text(encoding="utf-8")
    assert "insert ignore into locations" in sql.lower()
    for name in (
        "Gandhipuram, Coimbatore",
        "RS Puram, Coimbatore",
        "Peelamedu, Coimbatore",
        "Town Hall, Coimbatore",
    ):
        assert name in sql
    for forbidden in ("delete ", "truncate ", "drop ", "update locations"):
        assert forbidden not in sql.lower()


def test_map_api_dynamic_marker_colors_and_filters(client, fake_db):
    orig = fake_db.dispatch

    def four_zones_dispatch(sql, params):
        s = sql.lower()
        if "active_alert_count" in s:
            rows = [
                {"id": 1, "code": "CBE-GDP", "name": "Gandhipuram, Coimbatore", "district": "Central", "latitude": 11.0183, "longitude": 76.9725, "rainfall_mm_hr": 55.0, "water_level_cm": 48.0, "flow_rate_lps": 1200.0, "overflow_probability": 0.85, "prediction_created_at": "2026-12-22T16:00:00"},
                {"id": 2, "code": "CBE-RSP", "name": "RS Puram, Coimbatore", "district": "West", "latitude": 11.0089, "longitude": 76.9498, "rainfall_mm_hr": 28.0, "water_level_cm": 28.0, "flow_rate_lps": 700.0, "overflow_probability": 0.50, "prediction_created_at": "2026-12-22T16:00:00"},
                {"id": 3, "code": "CBE-PLM", "name": "Peelamedu, Coimbatore", "district": "East", "latitude": 11.0297, "longitude": 77.0028, "rainfall_mm_hr": 6.0, "water_level_cm": 12.0, "flow_rate_lps": 300.0, "overflow_probability": 0.18, "prediction_created_at": "2026-12-22T16:00:00"},
                {"id": 4, "code": "CBE-THL", "name": "Town Hall, Coimbatore", "district": "Old", "latitude": 10.9936, "longitude": 76.9628, "rainfall_mm_hr": None, "water_level_cm": None, "flow_rate_lps": None, "overflow_probability": None, "prediction_created_at": None},
            ]
            return rows[0], rows, 0, len(rows)
        return orig(sql, params)

    fake_db.dispatch = four_zones_dispatch

    res = client.get("/api/v1/dashboard/map")
    assert res.status_code == 200
    zones = {z["code"]: z for z in res.get_json()["data"]}
    assert zones["CBE-GDP"]["risk_label"] == "High" and zones["CBE-GDP"]["marker_color"] == "red"
    assert zones["CBE-RSP"]["risk_label"] == "Medium" and zones["CBE-RSP"]["marker_color"] == "orange"
    assert zones["CBE-PLM"]["risk_label"] == "Low" and zones["CBE-PLM"]["marker_color"] == "green"
    assert zones["CBE-THL"]["risk_label"] == "No prediction" and zones["CBE-THL"]["marker_color"] == "grey"
    assert "related_alerts" in zones["CBE-GDP"]

    only_high = client.get("/api/v1/dashboard/map?risk=high").get_json()["data"]
    assert [z["code"] for z in only_high] == ["CBE-GDP"]

    search_rsp = client.get("/api/v1/dashboard/map?q=RS%20Puram").get_json()["data"]
    assert [z["code"] for z in search_rsp] == ["CBE-RSP"]


def test_gis_map_and_location_detail_pages(client):
    with client.session_transaction() as sess:
        sess["user_id"] = 1
        sess["username"] = "admin_ops"
        sess["full_name"] = "Admin Operator"
        sess["role"] = "admin"

    html = client.get("/map").get_data(as_text=True)
    assert "leaflet" in html.lower()
    for eid in (
        "floodGisMap", "gisSearchInput", "gisRiskFilter", "gisLocationSelect",
        "gisShowAllBtn", "gisRefreshBtn", "gisRiskLegend", "gisDetailsPanel",
        "gisDetailRainfall", "gisDetailWaterLevel", "gisDetailFlowRate",
        "gisDetailProbability", "gisDetailPredTime", "gisDetailAlerts", "gisOpenFullDetailBtn",
    ):
        assert eid in html, f"Missing {eid} on /map"

    detail_html = client.get("/locations/1").get_data(as_text=True)
    assert "locationDetailRoot" in detail_html
    assert "ldAlertsBody" in detail_html

    loc_api = client.get("/api/v1/locations/1")
    assert loc_api.status_code == 200
    assert "related_alerts" in loc_api.get_json()["data"]
