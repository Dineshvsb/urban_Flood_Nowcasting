"""Endpoint tests across all 9 Flask Blueprints, JSON envelopes, auth, and route uniqueness."""

from __future__ import annotations


def test_no_duplicate_routes(app):
    seen: set[tuple[str, str]] = set()
    for rule in app.url_map.iter_rules():
        if rule.endpoint == "static":
            continue
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            key = (rule.rule, method)
            assert key not in seen, f"Duplicate route detected: {key}"
            seen.add(key)


def test_health_ok_and_degraded(client, fake_db):
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["success"] is True
    assert body["data"]["database"]["connected"] is True

    fake_db.connected = False
    resp2 = client.get("/api/v1/health")
    assert resp2.status_code == 503
    assert resp2.get_json()["data"]["status"] == "degraded"


def test_security_headers_present(client):
    resp = client.get("/api/v1/health")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["Cache-Control"] == "no-store"


def test_dashboard_endpoints(client):
    for path in (
        "/api/v1/dashboard/summary",
        "/api/v1/dashboard/map",
        "/api/v1/dashboard/trends?hours=24",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, path
        payload = resp.get_json()
        assert payload["success"] is True
        assert "timestamp" in payload["meta"]


def test_locations_crud_and_validation(client, auth_headers, fake_db):
    assert client.get("/api/v1/locations").status_code == 200
    assert client.get("/api/v1/locations/1").status_code == 200
    assert client.get("/api/v1/locations/999").status_code == 404

    # Auth required for POST
    assert client.post("/api/v1/locations", json={}).status_code == 401
    # Viewer forbidden for POST
    viewer = auth_headers(role="viewer")
    assert client.post("/api/v1/locations", json={}, headers=viewer).status_code == 403

    op = auth_headers(role="operator")
    bad = client.post("/api/v1/locations", json={"code": "Z1", "name": "Bad", "latitude": 120, "longitude": 80}, headers=op)
    assert bad.status_code == 400
    assert bad.get_json()["error"]["code"] == "VALIDATION_ERROR"

    created = client.post(
        "/api/v1/locations",
        json={"code": "zone-e5", "name": "West Reservoir", "latitude": 13.05, "longitude": 80.18},
        headers=op,
    )
    assert created.status_code == 201
    assert fake_db.commits >= 1

    fake_db.duplicate_location_code = True
    dup = client.post(
        "/api/v1/locations",
        json={"code": "ZONE-A1", "name": "Dup", "latitude": 13.05, "longitude": 80.18},
        headers=op,
    )
    assert dup.status_code == 409

    # DELETE requires admin (soft deactivate)
    assert client.delete("/api/v1/locations/1", headers=op).status_code == 403
    admin = auth_headers(role="admin")
    assert client.delete("/api/v1/locations/1", headers=admin).status_code == 200


def test_rainfall_endpoints(client, auth_headers):
    assert client.get("/api/v1/rainfall").status_code == 200
    assert client.get("/api/v1/rainfall/latest").status_code == 200
    assert client.get("/api/v1/rainfall/summary?hours=12&location_id=1").status_code == 200
    assert client.get("/api/v1/rainfall/10").status_code == 200

    op = auth_headers(role="operator")
    bad = client.post("/api/v1/rainfall", json={"location_id": 1, "rainfall_mm_hr": -5}, headers=op)
    assert bad.status_code == 400

    ok = client.post("/api/v1/rainfall", json={"location_id": 1, "rainfall_mm_hr": 22.5, "source": "radar"}, headers=op)
    assert ok.status_code == 201

    bulk = client.post(
        "/api/v1/rainfall/bulk",
        json={"records": [{"location_id": 1, "rainfall_mm_hr": 12.0}, {"location_id": 1, "rainfall_mm_hr": 18.0}]},
        headers=op,
    )
    assert bulk.status_code == 201
    assert bulk.get_json()["data"]["inserted"] == 2


def test_drainage_endpoints_and_auto_utilization(client, auth_headers, fake_db):
    assert client.get("/api/v1/drainage").status_code == 200
    assert client.get("/api/v1/drainage/latest").status_code == 200
    assert client.get("/api/v1/drainage/critical").status_code == 200
    assert client.get("/api/v1/drainage/20").status_code == 200

    op = auth_headers(role="operator")
    ok = client.post(
        "/api/v1/drainage",
        json={"location_id": 1, "water_level_cm": 32.0, "flow_rate_lps": 700.0},
        headers=op,
    )
    assert ok.status_code == 201
    insert_calls = [p for sql, p in fake_db.executed if sql.lower().startswith("insert into drainage_data")]
    assert insert_calls, "Expected drainage_data insert"
    assert insert_calls[-1][3] == 50.0  # 700 / 1400 * 100


def test_predictions_and_alerts_endpoints(client, auth_headers):
    assert client.get("/api/v1/predictions").status_code == 200
    assert client.get("/api/v1/predictions/latest").status_code == 200
    assert client.get("/api/v1/predictions/40").status_code == 200

    op = auth_headers(role="operator")
    run = client.post("/api/v1/predictions/run", json={"location_id": 1, "horizon_minutes": 60}, headers=op)
    assert run.status_code == 201
    assert run.get_json()["data"]["summary"]["predictions_created"] == 1
    # Phase 8 evaluator triggers both high_flood_probability (92%) and drainage_blockage (partial, 45%)
    assert run.get_json()["data"]["summary"]["alerts_triggered"] == 2
    assert len(run.get_json()["data"]["alerts_triggered"]) == 2

    assert client.get("/api/v1/alerts").status_code == 200
    assert client.get("/api/v1/alerts/active").status_code == 200
    assert client.get("/api/v1/alerts/50").status_code == 200

    assert client.patch("/api/v1/alerts/50/acknowledge", headers=op).status_code == 200
    assert client.patch("/api/v1/alerts/50/resolve", json={"resolution_note": "Pumps cleared surge"}, headers=op).status_code == 200
    # Dismiss requires admin
    assert client.patch("/api/v1/alerts/50/dismiss", headers=op).status_code == 403
    assert client.patch("/api/v1/alerts/50/dismiss", headers=auth_headers(role="admin")).status_code == 200


def test_weather_endpoints_cached_fallback(client, auth_headers):
    assert client.get("/api/v1/weather").status_code == 200
    assert client.get("/api/v1/weather/latest").status_code == 200
    live = client.get("/api/v1/weather/live/1")
    assert live.status_code == 200
    assert live.get_json()["data"]["mode"] == "cached_fallback"

    op = auth_headers(role="operator")
    ok = client.post("/api/v1/weather", json={"location_id": 1, "temperature_c": 27.5, "humidity_pct": 85.0}, headers=op)
    assert ok.status_code == 201


def test_admin_auth_rbac_and_endpoints(client, auth_headers):
    # Login fails with wrong password
    bad = client.post("/api/v1/admin/auth/login", json={"identifier": "admin_ops", "password": "wrongpassword"})
    assert bad.status_code == 401

    # Login succeeds and omits password_hash
    login = client.post("/api/v1/admin/auth/login", json={"identifier": "admin_ops", "password": "StrongPass!123"})
    assert login.status_code == 200
    data = login.get_json()["data"]
    assert "token" in data
    assert "password_hash" not in data["user"]

    token_hdr = {"Authorization": f"Bearer {data['token']}"}
    me = client.get("/api/v1/admin/auth/me", headers=token_hdr)
    assert me.status_code == 200
    assert "password_hash" not in me.get_json()["data"]

    op = auth_headers(role="operator")
    assert client.get("/api/v1/admin/users", headers=op).status_code == 403
    assert client.get("/api/v1/admin/config", headers=op).status_code == 403
    assert client.get("/api/v1/admin/logs", headers=op).status_code == 403

    admin = auth_headers(role="admin")
    assert client.get("/api/v1/admin/users", headers=admin).status_code == 200
    assert client.get("/api/v1/admin/config", headers=admin).status_code == 200
    assert client.get("/api/v1/admin/logs", headers=admin).status_code == 200
    assert client.get("/api/v1/admin/history", headers=admin).status_code == 200

    # Config type validation rejects non-float for float key
    bad_cfg = client.put("/api/v1/admin/config/rainfall_weight", json={"config_value": "not-a-number"}, headers=admin)
    assert bad_cfg.status_code == 400
    good_cfg = client.put("/api/v1/admin/config/rainfall_weight", json={"config_value": 0.6}, headers=admin)
    assert good_cfg.status_code == 200

    # Prevent self-deactivation
    self_deact = client.patch("/api/v1/admin/users/1", json={"is_active": False}, headers=admin)
    assert self_deact.status_code == 400

    # History creation
    hist = client.post(
        "/api/v1/admin/history",
        json={"location_id": 1, "event_date": "2026-10-12", "severity": "moderate", "peak_rainfall_mm_hr": 41.0},
        headers=op,
    )
    assert hist.status_code == 201


def test_unknown_route_returns_json_404(client):
    resp = client.get("/api/v1/does-not-exist")
    assert resp.status_code == 404
    body = resp.get_json()
    assert body["success"] is False
    assert body["error"]["code"] == "NOT_FOUND"
