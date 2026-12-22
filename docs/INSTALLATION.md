# Installation Guide

## Prerequisites

- **Python** 3.11–3.13 (verified on Python `3.13.5` on Windows)
- **MySQL 8.0** running locally or remotely (default `localhost:3306`, `caching_sha2_password` supported via `mysql-connector-python`)
- Modern web browser (Chrome, Edge, Firefox) with internet access for CDN assets (Google Fonts `Inter`/`Poppins`, Bootstrap Icons, Bootstrap 5 grid, Chart.js 4.4.4, Leaflet 1.9.4, OpenStreetMap tiles)

## Step 1: Virtual Environment (Recommended)

```powershell
cd c:\Projects\URBAN
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Note: The single standardized MySQL driver is `mysql-connector-python==9.7.0`.

## Step 2: Environment Configuration

```powershell
Copy-Item .env.example .env
```

Edit `.env` with strong values:

| Variable | Description | Default |
|---|---|---|
| `FLASK_ENV` | `development`, `testing`, or `production` | `development` |
| `SECRET_KEY` | Random secret (`>= 32` chars required in production) | ephemeral warning in dev |
| `DB_HOST` / `DB_PORT` | MySQL 8.0 host and port | `localhost` / `3306` |
| `DB_NAME` | Target MySQL schema | `urban_flood_db` |
| `DB_USER` / `DB_PASSWORD` | MySQL account credentials | `root` / empty |
| `DB_POOL_SIZE` | Connection pool size (1–32) | `5` |
| `REMEMBER_ME_DAYS` | Persistent session duration when checked | `14` |
| `REQUIRE_AUTH_FOR_READS` | Require login on read-only telemetry APIs | `false` |
| `SESSION_COOKIE_SECURE` | Set `true` behind HTTPS in production | `false` |
| `WEATHER_EXTERNAL_ENABLED` | Enable live outbound Open-Meteo API calls | `false` |

Generate a secure `SECRET_KEY`:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

## Step 3: Database Migration & Admin Creation

See [DATABASE_SETUP.md](DATABASE_SETUP.md) for full details.

## Step 4: Run the Application

Development:

```powershell
python app.py
```

Production (Gunicorn / WSGI behind HTTPS reverse proxy):

```bash
FLASK_ENV=production gunicorn -w 2 -b 0.0.0.0:8000 "app:create_app('production')"
```

Note: `ProductionConfig.validate()` fails fast if `SECRET_KEY` is shorter than 32 characters or `DB_PASSWORD` is empty.
