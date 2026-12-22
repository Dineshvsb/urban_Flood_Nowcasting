# Testing Guide

## Automated Test Suite

```powershell
python -m pytest -v
```

Test modules under `tests/`:
- `test_api_endpoints.py` — Duplicate route guard, health, security headers, v1 CRUD, RBAC, JSON 404
- `test_auth_and_ui.py` — Palette tokens, open-redirect guard, CSRF enforcement, registration forced `viewer` role, remember-me cookies, logout, RBAC matrix, nav link crawl, password change
- `test_migrations_static.py` — Verifies zero destructive SQL and complete PK/FK/CHECK/index coverage
- `test_mysql_integration.py` — Live MySQL 8.0 verification (auto-skips cleanly if `.env` credentials are not configured)
- `test_phase4_dashboard.py` — `GET /api/dashboard`, `GET /api/chart-data`, empty-DB zero-hardcode check, CSV formula guard, UI elements
- `test_phase5_monitoring.py` — Rainfall & drainage CRUD, condition classification, Open-Meteo mocked sync, 4 charts, CSV export, UI
- `test_phase6_ml.py` — Preprocessing, thresholds, insufficient-data refusal, isolated `tmp_path` RandomForest train/eval/save/load/predict cycle, prototype `metrics: null`, UI
- `test_phase7_gis.py` — Non-destructive Coimbatore migration, dynamic marker colour mapping (`green`/`orange`/`red`/`grey`), filters, `/map` & `/locations/<id>` UI
- `test_phase8_alerts.py` — All 5 alert types, zero fake alerts, deduplication, alert details, CSV export, notification bell read/read-all
- `test_phase9_admin_reports.py` — Pure-Python multi-page PDF 1.4 validation, admin RBAC, 6 stats, user CRUD/delete guards, DB browser, all 5 CSV & PDF reports
- `test_services_and_transactions.py` — Coupling scoring, cooldown deduplication, rollback on mid-transaction failure, last-admin guard, placeholder checks

## Syntax & Template Checks

```powershell
Get-ChildItem static\js\*.js | ForEach-Object { node --check $_.FullName }
python -m compileall app.py config.py database repositories services routes ml utils
```

## Live End-to-End Verification Checklist (After Configuring `.env`)

1. `python scripts/verify_backend.py --inspect`
2. `python scripts/verify_backend.py --migrate --seed --telemetry`
3. `python -m pytest tests/test_mysql_integration.py -v`
4. Start `python app.py` and verify `/`, `/register`, `/login`, `/dashboard`, `/map`, `/rainfall`, `/drainage`, `/predictions`, `/alerts`, `/profile`, `/admin`, and PDF/CSV downloads in a browser with DevTools Console open (zero console errors).
