"""Phase 9 tests: Admin stats, user search/detail/delete, DB browser, CSV & real PDF 1.4 reports, RBAC."""

from __future__ import annotations

from utils.pdf_report import build_tabular_pdf


def test_pdf_builder_generates_valid_multipage_pdf():
    rows = [[i, f"CBE-{i}", f"Zone {i}", 42.5, "High"] for i in range(1, 30)]  # Forces 2 pages (>22 rows)
    pdf_bytes = build_tabular_pdf("Flood Report Test", "Unit test subtitle", ["ID", "Code", "Name", "Prob", "Risk"], rows)
    assert pdf_bytes.startswith(b"%PDF-1.4")
    assert b"/Count 2" in pdf_bytes
    assert b"xref\n" in pdf_bytes
    assert pdf_bytes.rstrip().endswith(b"%%EOF")


def test_admin_rbac_stats_user_crud_and_db_browser(client, auth_headers):
    op = auth_headers(role="operator")
    admin = auth_headers(role="admin")

    # Strict server-side RBAC on all admin endpoints
    for url in (
        "/api/v1/admin/stats",
        "/api/v1/admin/users/1",
        "/api/v1/admin/records/locations",
        "/api/v1/admin/reports/rainfall?format=pdf",
    ):
        assert client.get(url).status_code == 401, url
        assert client.get(url, headers=op).status_code == 403, url

    # 6 Admin Dashboard stats
    stats = client.get("/api/v1/admin/stats", headers=admin)
    assert stats.status_code == 200
    sdata = stats.get_json()["data"]
    for key in ("total_users", "active_locations", "rainfall_records", "drainage_records", "flood_predictions", "unresolved_alerts"):
        assert key in sdata

    # User search & safe detail view
    assert client.get("/api/v1/admin/users?q=admin&role=admin", headers=admin).status_code == 200
    detail = client.get("/api/v1/admin/users/1", headers=admin).get_json()["data"]
    assert "password_hash" not in detail

    # Self-deletion blocked; non-admin user deletion succeeds
    assert client.delete("/api/v1/admin/users/1", headers=admin).status_code == 400
    assert client.delete("/api/v1/admin/users/2", headers=admin).status_code == 200

    # DB Record Browser: allowlisted table succeeds without password_hash; invalid table rejected
    users_browse = client.get("/api/v1/admin/records/users", headers=admin)
    assert users_browse.status_code == 200
    assert "password_hash" not in users_browse.get_json()["meta"]["columns"]
    assert client.get("/api/v1/admin/records/secret_table;drop", headers=admin).status_code == 400


def test_all_five_reports_export_csv_and_pdf(client, auth_headers):
    admin = auth_headers(role="admin")
    for rtype in ("rainfall", "drainage", "predictions", "alerts", "locations"):
        csv_resp = client.get(f"/api/v1/admin/reports/{rtype}?format=csv", headers=admin)
        assert csv_resp.status_code == 200, rtype
        assert csv_resp.mimetype == "text/csv"
        assert "attachment;" in csv_resp.headers.get("Content-Disposition", "")

        pdf_resp = client.get(f"/api/v1/admin/reports/{rtype}?format=pdf", headers=admin)
        assert pdf_resp.status_code == 200, rtype
        assert pdf_resp.mimetype == "application/pdf"
        assert pdf_resp.data.startswith(b"%PDF-1.4")
        assert pdf_resp.data.rstrip().endswith(b"%%EOF")

    assert client.get("/api/v1/admin/reports/unknown?format=csv", headers=admin).status_code == 400


def test_admin_console_page_renders_all_phase9_panels(client):
    with client.session_transaction() as sess:
        sess["user_id"] = 1
        sess["username"] = "admin_ops"
        sess["full_name"] = "Admin Operator"
        sess["role"] = "admin"

    html = client.get("/admin").get_data(as_text=True)
    for eid in (
        "statUsers", "statLocations", "statRainfall", "statDrainage", "statPredictions", "statAlerts",
        "adminTableSelect", "adminBrowseBtn", "adminUserSearch", "openCreateUserBtn",
        "openCreateLocBtn", "adminAlertsWrap", "adminPredsBody", "adminConfigBody", "adminLogsBody",
    ):
        assert eid in html, f"Missing {eid} on /admin"
    assert 'data-export-report="locations"' in html
    assert client.get("/admin/reports").status_code == 200
