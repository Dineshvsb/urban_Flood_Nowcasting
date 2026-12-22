# System Architecture

## High-Level Flow

```mermaid
flowchart LR
    UI["Browser UI (Jinja2 + Bootstrap 5 + Chart.js + Leaflet.js)"] --> Routes["Flask Blueprints (routes/)"]
    API["REST Clients (Bearer Token)"] --> Routes
    Routes --> Sec["Security / CSRF / RBAC (utils/)"]
    Routes --> Services["Service Layer (services/)"]
    Services --> ML["ML & Prototype Engine (ml/)"]
    Services --> Repos["Parameterized SQL Repositories (repositories/)"]
    Services --> Ext["Open-Meteo Weather API (optional)"]
    Repos --> Pool["MySQLConnectionPool & Transactions (database/)"]
    Pool --> DB["MySQL 8.0 (urban_flood_db)"]
```

## Layering Principles

1. **Routes (`routes/`)**: Thin Flask Blueprints handling HTTP parsing, input validation, RBAC decorators, and JSON/HTML/CSV/PDF responses. Zero raw SQL in routes. Duplicate `(rule, method)` detection runs automatically at app startup.
2. **Services (`services/`)**: Domain rules, transaction boundaries (`with db.transaction()`), condition classification, alert deduplication, CSV formula neutralization, PDF export, and audit logging.
3. **Repositories (`repositories/`)**: Pure parameterized SQL (`%s` placeholders) inheriting from `BaseRepository`. All dynamic column updates and sort fields pass through strict hardcoded allowlists.
4. **Database (`database/`)**: Lazy `MySQLConnectionPool` (`mysql-connector-python`), atomic commit/rollback transactions, idempotent migration runner (`schema_migrations`), safe additive column and index checks.
5. **ML Package (`ml/`)**: Shared train/inference feature engineering (`features.py`), reproducible CLI training pipeline (`train.py`), and honest loader (`predictor.py`) that refuses to fabricate accuracy.
6. **Frontend (`templates/`, `static/`)**: Unified Smart City Disaster Intelligence theme (`theme.css`), reusable Jinja components (collapsible sidebar, header, notification bell, modal, toasts), and XSS-safe modular JS (`UFI.escapeHtml`, CSRF-aware `UFI.apiFetch`).

## Directory Structure

```text
c:\Projects\URBAN\
├── app.py                   # Application factory & Flask CLI
├── config.py                # Dev / Test / Production environment configs
├── requirements.txt         # Pinned single-driver dependencies
├── .env.example             # Safe configuration template
├── database/                # Pool, BaseRepository, migrate.py, seed.py, migrations/001..006
├── repositories/            # 10 parameterized SQL repositories
├── services/                # 9 business logic & transaction services
├── routes/                  # 11 Flask Blueprints (10 API + web UI)
├── ml/                      # features.py, train.py, predictor.py, artifacts/
├── utils/                   # csrf.py, exceptions.py, pdf_report.py, responses.py, security.py, validators.py
├── scripts/verify_backend.py
├── static/css/theme.css
├── static/js/               # app, auth, dashboard, rainfall, drainage, predictions, gis_map, alerts, admin, module_view
├── templates/               # base, app_layout, landing, auth/, components/, dashboard/, pages/, errors/
├── tests/                   # 10 pytest test modules covering all phases
└── docs/                    # Project documentation suite
```
