"""Comprehensive Phase 3 tests: registration, login, remember-me, CSRF, RBAC, logout, and UI link integrity."""

from __future__ import annotations

import re

from utils.security import is_safe_next_url


def _extract_csrf(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match, "Expected csrf_token hidden input or meta tag"
    return match.group(1)


def _extract_meta_csrf(html: str) -> str:
    match = re.search(r'<meta\s+name="csrf-token"\s+content="([^"]+)"', html)
    assert match, "Expected csrf-token meta tag"
    return match.group(1)


def test_landing_and_design_tokens(client):
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "UrbanFlood IQ" in html
    assert "/login" in html
    assert "/register" in html

    css_resp = client.get("/static/css/theme.css")
    assert css_resp.status_code == 200
    css = css_resp.get_data(as_text=True)
    for color in ("#101B2D", "#142338", "#1C3047", "#22C7D9", "#3B82F6", "#22C55E", "#F59E0B", "#EF4444", "#F8FAFC", "#94A3B8"):
        assert color.lower() in css.lower(), f"Missing palette token {color}"


def test_safe_next_url_blocks_open_redirects():
    assert is_safe_next_url("/dashboard") is True
    assert is_safe_next_url("/admin/users?page=2") is True
    assert is_safe_next_url("https://evil.example/steal") is False
    assert is_safe_next_url("//evil.example") is False
    assert is_safe_next_url("/\\evil.example") is False
    assert is_safe_next_url("javascript:alert(1)") is False


def test_registration_csrf_validation_and_role_enforcement(client, fake_db):
    # Missing CSRF token rejected
    no_csrf = client.post("/register", data={"full_name": "A B"})
    assert no_csrf.status_code == 403

    page = client.get("/register")
    assert page.status_code == 200
    token = _extract_csrf(page.get_data(as_text=True))

    # Validation mismatch
    bad = client.post(
        "/register",
        data={
            "csrf_token": token,
            "full_name": "New Viewer",
            "username": "new_viewer",
            "email": "new@example.org",
            "password": "Password123!",
            "confirm_password": "DifferentPassword!",
        },
    )
    assert bad.status_code == 200
    assert "Passwords do not match." in bad.get_data(as_text=True)

    # Attempt privilege escalation via role='admin' -> MUST still insert 'viewer'
    ok = client.post(
        "/register",
        data={
            "csrf_token": token,
            "full_name": "New Viewer",
            "username": "new_viewer",
            "email": "new@example.org",
            "password": "Password123!",
            "confirm_password": "Password123!",
            "role": "admin",
        },
        follow_redirects=False,
    )
    assert ok.status_code == 302
    assert "/dashboard" in ok.headers["Location"]
    user_inserts = [p for sql, p in fake_db.executed if sql.lower().startswith("insert into users")]
    assert user_inserts, "Expected INSERT INTO users"
    assert user_inserts[-1][4] == "viewer"
    assert user_inserts[-1][2] != "Password123!"  # Werkzeug hash, never plaintext

    # Newly registered viewer cannot access /admin
    assert client.get("/admin", headers={"Accept": "text/html"}).status_code == 403


def test_login_remember_me_open_redirect_and_logout(client):
    page = client.get("/login")
    assert page.status_code == 200
    token = _extract_csrf(page.get_data(as_text=True))

    # Missing CSRF rejected
    assert client.post("/login", data={"identifier": "admin_ops", "password": "StrongPass!123"}).status_code == 403

    # Wrong password rejected
    bad = client.post(
        "/login",
        data={"csrf_token": token, "identifier": "admin_ops", "password": "wrong"},
    )
    assert bad.status_code == 200
    assert "Invalid username/email or password." in bad.get_data(as_text=True)

    # Remember-me + open redirect attempt safely redirected to /admin
    ok = client.post(
        "/login",
        data={
            "csrf_token": token,
            "identifier": "admin_ops",
            "password": "StrongPass!123",
            "remember_me": "on",
            "next": "https://evil.example/phish",
        },
        follow_redirects=False,
    )
    assert ok.status_code == 302
    assert ok.headers["Location"].endswith("/admin")
    set_cookie = ok.headers.get("Set-Cookie", "")
    assert "HttpOnly" in set_cookie
    assert "SameSite=Lax" in set_cookie
    assert "Expires=" in set_cookie  # persistent remember-me cookie

    # Logout without CSRF fails
    assert client.post("/logout").status_code == 403

    dash = client.get("/dashboard")
    assert dash.status_code == 200
    new_csrf = _extract_csrf(dash.get_data(as_text=True))

    # Logout with valid CSRF clears session
    out = client.post("/logout", data={"csrf_token": new_csrf}, follow_redirects=False)
    assert out.status_code == 302
    assert "/login" in out.headers["Location"]

    # Protected route redirects to /login after logout
    after = client.get("/dashboard", follow_redirects=False)
    assert after.status_code == 302
    assert "/login" in after.headers["Location"]


def test_session_cookie_api_requires_csrf_header(client):
    page = client.get("/login")
    token = _extract_csrf(page.get_data(as_text=True))
    client.post(
        "/login",
        data={"csrf_token": token, "identifier": "admin_ops", "password": "StrongPass!123"},
    )
    dash_html = client.get("/dashboard").get_data(as_text=True)
    csrf_meta = _extract_meta_csrf(dash_html)

    # Missing X-CSRF-Token on cookie-authenticated POST /api/v1/locations -> 403
    blocked = client.post(
        "/api/v1/locations",
        json={"code": "ZONE-X1", "name": "Test Basin", "latitude": 13.0, "longitude": 80.2},
    )
    assert blocked.status_code == 403
    assert blocked.get_json()["error"]["code"] == "CSRF_INVALID"

    # Valid X-CSRF-Token succeeds
    allowed = client.post(
        "/api/v1/locations",
        json={"code": "ZONE-X1", "name": "Test Basin", "latitude": 13.0, "longitude": 80.2},
        headers={"X-CSRF-Token": csrf_meta},
    )
    assert allowed.status_code == 201


def test_rbac_matrix_and_all_internal_navigation_links(client):
    # Unauthenticated redirect
    for route in ("/dashboard", "/locations", "/rainfall", "/drainage", "/predictions", "/alerts", "/weather", "/profile", "/admin"):
        r = client.get(route, follow_redirects=False)
        assert r.status_code == 302, route
        assert "/login" in r.headers["Location"]

    # Operator role can view /admin/history but NOT /admin
    with client.session_transaction() as sess:
        sess["user_id"] = 2
        sess["username"] = "op_user"
        sess["full_name"] = "Field Operator"
        sess["role"] = "operator"
    assert client.get("/admin/history").status_code == 200
    assert client.get("/admin", headers={"Accept": "text/html"}).status_code == 403

    # Admin role: crawl every internal sidebar/header link -> zero 404s
    with client.session_transaction() as sess:
        sess["user_id"] = 1
        sess["username"] = "admin_ops"
        sess["full_name"] = "Admin Operator"
        sess["role"] = "admin"

    admin_page = client.get("/admin")
    assert admin_page.status_code == 200
    html = admin_page.get_data(as_text=True)
    hrefs = sorted(set(re.findall(r'href="(/[^"#?]*)"', html)))
    checked = 0
    for href in hrefs:
        if href.startswith("/static/"):
            continue
        r = client.get(href, follow_redirects=False)
        assert r.status_code in (200, 302), f"Broken nav link: {href} -> {r.status_code}"
        checked += 1
    assert checked >= 12


def test_profile_password_change(client, fake_db):
    page = client.get("/login")
    token = _extract_csrf(page.get_data(as_text=True))
    client.post(
        "/login",
        data={"csrf_token": token, "identifier": "admin_ops", "password": "StrongPass!123"},
    )
    prof = client.get("/profile")
    assert prof.status_code == 200
    csrf_tok = _extract_csrf(prof.get_data(as_text=True))

    wrong = client.post(
        "/profile",
        data={
            "csrf_token": csrf_tok,
            "current_password": "BadCurrentPassword",
            "new_password": "NewStrongPassword!9",
            "confirm_password": "NewStrongPassword!9",
        },
    )
    assert wrong.status_code == 200
    assert "Current password is incorrect." in wrong.get_data(as_text=True)

    good = client.post(
        "/profile",
        data={
            "csrf_token": csrf_tok,
            "current_password": "StrongPass!123",
            "new_password": "NewStrongPassword!9",
            "confirm_password": "NewStrongPassword!9",
        },
    )
    assert good.status_code == 200
    assert "Password updated successfully." in good.get_data(as_text=True)
    assert any(sql.lower().startswith("update users set password_hash") for sql, _ in fake_db.executed)
