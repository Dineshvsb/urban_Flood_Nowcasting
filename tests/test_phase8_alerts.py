"""Phase 8 tests: Automated alert types, deduplication, no fake alerts, notifications, and Alert Center UI."""

from __future__ import annotations

from services.alert_service import AlertService


def test_build_candidates_all_five_alert_types_and_no_fake_alerts():
    loc = {"id": 1, "code": "CBE-GDP", "name": "Gandhipuram, Coimbatore", "critical_water_level_cm": 50.0}
    cfg = {
        "ml_low_max_pct": "34",
        "ml_medium_max_pct": "69",
        "drainage_blocked_pct": "70",
        "drainage_warning_blockage_pct": "30",
        "drainage_abnormal_flow_low_pct": "5",
        "drainage_abnormal_flow_high_pct": "110",
    }

    # Normal telemetry & low probability -> ZERO alerts (never fake alerts)
    normal = AlertService._build_candidates(
        loc,
        {"id": 1, "rainfall_mm_hr": 5.0},
        {"id": 2, "water_level_cm": 12.0, "capacity_utilization_pct": 25.0, "blockage_pct": 5.0, "blockage_status": "clear"},
        {"id": 3, "overflow_probability": 0.18},
        cfg,
    )
    assert normal == []

    # High probability + blockage + critical water level + surge flow
    high_cands = AlertService._build_candidates(
        loc,
        {"id": 1, "rainfall_mm_hr": 62.0},
        {"id": 2, "water_level_cm": 56.0, "capacity_utilization_pct": 120.0, "blockage_pct": 80.0, "blockage_status": "blocked"},
        {"id": 3, "overflow_probability": 0.88},
        cfg,
    )
    types_high = {c["alert_type"] for c in high_cands}
    assert types_high == {
        "high_flood_probability",
        "drainage_blockage",
        "critical_water_level",
        "abnormal_drainage_flow",
    }

    # Medium risk + choked low flow during heavy rain
    med_cands = AlertService._build_candidates(
        loc,
        {"id": 1, "rainfall_mm_hr": 32.0},
        {"id": 2, "water_level_cm": 20.0, "capacity_utilization_pct": 2.0, "blockage_pct": 10.0, "blockage_status": "clear"},
        {"id": 3, "overflow_probability": 0.52},
        cfg,
    )
    types_med = {c["alert_type"] for c in med_cands}
    assert "medium_flood_risk" in types_med
    assert "abnormal_drainage_flow" in types_med


def test_alert_evaluation_deduplicates_unresolved_alerts(client, auth_headers, fake_db):
    op = auth_headers(role="operator")
    first = client.post("/api/v1/alerts/evaluate", json={"location_id": 1}, headers=op)
    assert first.status_code == 200
    assert first.get_json()["data"]["alerts_created"] >= 1

    # With unresolved alerts already present, evaluation produces 0 duplicates
    fake_db.active_alert_exists_in_cooldown = True
    second = client.post("/api/v1/alerts/evaluate", json={"location_id": 1}, headers=op)
    assert second.status_code == 200
    assert second.get_json()["data"]["alerts_created"] == 0


def test_alert_details_filters_export_and_notification_read_workflow(client, auth_headers):
    # Filters (unresolved / resolved / severity / type / search / sort)
    assert client.get("/api/v1/alerts?status=unresolved&severity=emergency&alert_type=high_flood_probability&q=Gandhipuram&sort_by=severity&sort_dir=desc").status_code == 200
    assert client.get("/api/v1/alerts?status=resolved").status_code == 200

    # Complete alert details include related telemetry & prediction
    det = client.get("/api/v1/alerts/50")
    assert det.status_code == 200
    d = det.get_json()["data"]
    assert "related_rainfall" in d
    assert "related_drainage" in d
    assert "related_prediction" in d
    assert "trigger_reason" in d
    assert "notifications" in d

    # Export CSV
    exp = client.get("/api/v1/alerts/export?status=unresolved")
    assert exp.status_code == 200
    assert exp.mimetype == "text/csv"
    assert "alert_type,severity,status" in exp.get_data(as_text=True)

    # Notification Centre feed & read actions
    feed = client.get("/api/v1/alerts/notifications")
    assert feed.status_code == 200
    fdata = feed.get_json()["data"]
    assert "unread_count" in fdata
    assert len(fdata["items"]) >= 1

    assert client.patch("/api/v1/alerts/notifications/80/read").status_code == 401
    user_hdr = auth_headers(role="viewer")
    assert client.patch("/api/v1/alerts/notifications/80/read", headers=user_hdr).status_code == 200
    assert client.patch("/api/v1/alerts/notifications/read-all", headers=user_hdr).status_code == 200


def test_alert_center_and_notification_bell_render(client):
    with client.session_transaction() as sess:
        sess["user_id"] = 1
        sess["username"] = "admin_ops"
        sess["full_name"] = "Admin Operator"
        sess["role"] = "admin"

    html = client.get("/alerts").get_data(as_text=True)
    for eid in (
        "alertsCenterRoot", "alertEvaluateBtn", "alertExportBtn", "alertSearch",
        "alertSeverityFilter", "alertTypeFilter", "alertLocFilter",
        "alertsTableBody", "notifBadge", "notifList", "notifMarkAllBtn",
    ):
        assert eid in html, f"Missing {eid} on /alerts"
    assert "Unresolved" in html
    assert "Resolved" in html
