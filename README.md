# Urban Flood Nowcasting System (Drainage & Rainfall Coupling)

A modular Flask + MySQL 8.0 disaster intelligence platform that couples urban rainfall telemetry, stormwater drainage hydraulics, weather context, machine-learning flood risk estimation, Leaflet.js GIS mapping, automated alerting, and CSV/PDF reporting.

**Design Theme:** Smart City Disaster Intelligence (`#101B2D` background, `#142338` sidebar, `#1C3047` cards, `#22C7D9` cyan accents).

## Integrated Modules

1. **User Authentication & RBAC** — Registration (forced `viewer` role), login with remember-me, Werkzeug password hashing, session-backed CSRF protection, profile password change, and `admin`/`operator`/`viewer` access control.
2. **Interactive Dashboard (`/dashboard`)** — 6 clickable KPI cards, 4 Chart.js visualizations, location & date-range filters, 30-second auto-refresh (preserving filters), CSV export, recent alerts, and activity feed (`GET /api/dashboard`, `GET /api/chart-data`).
3. **Rainfall Monitoring (`/rainfall`)** — CRUD, search, filter, sort, pagination, remarks, CSV export, 4 charts (hourly/daily/weekly/comparison), and optional Open-Meteo live sync (`source='api'`).
4. **Drainage Monitoring (`/drainage`)** — CRUD, blockage status, configurable condition classification (`Normal`/`Warning`/`Critical`/`Blocked`), SVG water-level gauges, flow-rate utilization bars, historical & comparison charts, and CSV export.
5. **ML Flood Prediction Engine (`/predictions`)** — Shared Pandas/NumPy/Scikit-learn pipeline (`ml/train.py`, `ml/predictor.py`), versioned artifact loading, configurable `Low`/`Medium`/`High` thresholds (`0–34`, `35–69`, `70–100`), SVG probability gauge, contributing factor chart, save to MySQL, and CSV report export. **Honest Prototype Status:** Runs in labeled `prototype-coupling-v1` mode until a sufficient labeled dataset is trained via `python -m ml.train`.
6. **GIS Flood Map (`/map`)** — Leaflet.js + OpenStreetMap displaying the 4 Coimbatore locations (`Gandhipuram`, `RS Puram`, `Peelamedu`, `Town Hall`), dynamic Green/Orange/Red/Grey markers, pulsing high-risk halo, filters, search, details side panel, and `/locations/<id>` full detail view.
7. **Flood Alert & Notification Management (`/alerts`)** — Automated non-fake triggers for all 5 alert types, unresolved deduplication, alert details modal linking rainfall/drainage/prediction records, acknowledge/resolve workflows, CSV export, and polling notification bell with unread count + mark-read.
8. **Admin Management & Reporting (`/admin`, `/admin/reports`)** — 6 admin KPIs, user search/detail/role/toggle/delete, location CRUD, allowlisted read-only DB record browser, threshold editor, audit logs, and real **CSV + pure-Python PDF 1.4** exports across all 5 report types.

## Quick Start

```powershell
# 1. Install pinned dependencies (Python 3.13 compatible)
pip install -r requirements.txt

# 2. Configure environment (never commit .env)
Copy-Item .env.example .env
# Edit .env with SECRET_KEY, DB_USER, DB_PASSWORD (MySQL 8.0)

# 3. Inspect existing database & apply non-destructive migrations (001-006 + additive columns/indexes)
python scripts/verify_backend.py --inspect
python scripts/verify_backend.py --migrate
python scripts/verify_backend.py --seed --telemetry   # optional sample records

# 4. Create first admin account securely (prompts for password)
flask --app app.py create-admin --username admin --email admin@example.org --full-name "System Admin"

# 5. Start the server
python app.py
```

Open `http://127.0.0.1:5000`.

## Current Verification Status

- Automated unit, API, security, RBAC, PDF/CSV, static SQL, JS syntax, Python compile, and Jinja2 template tests pass (`tests/`).
- **Pending Live Environment Verification:** Live MySQL 8.0 integration (`tests/test_mysql_integration.py`) requires setting `DB_USER` and `DB_PASSWORD` in `.env` (currently absent; `root@localhost` requires a password — `errno=1045`).
- **Pending Labeled ML Dataset:** `ml/artifacts/` intentionally contains no fabricated trained model; predictions run in transparent prototype mode until trained on real labeled data.

## Documentation

- [Installation Guide](docs/INSTALLATION.md)
- [Database Setup Guide](docs/DATABASE_SETUP.md)
- [Architecture Overview](docs/ARCHITECTURE.md)
- [API Documentation](docs/API_DOCUMENTATION.md)
- [ML Training Guide](docs/ML_TRAINING_GUIDE.md)
- [Testing Guide](docs/TESTING_GUIDE.md)
- [User Manual](docs/USER_MANUAL.md)
- [Phase 10 Testing Report](docs/TESTING_REPORT.md)
