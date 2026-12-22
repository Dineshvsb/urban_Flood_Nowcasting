"""Live MySQL 8.0 integration test (auto-skips if credentials are not yet configured)."""

from __future__ import annotations

import pytest

from app import create_app
from database.migrate import REQUIRED_TABLES, inspect_database
from utils.exceptions import DatabaseError


def _live_app():
    return create_app(env_name="development")


def test_live_mysql_connection_and_schema():
    flask_app = _live_app()
    db = flask_app.extensions["db_manager"]
    try:
        report = inspect_database(db)
    except DatabaseError as exc:
        pytest.skip(f"Live MySQL credentials not configured or denied ({exc.details}); configure .env to run.")

    assert report["database"] == "urban_flood_db"
    if not report["exists"]:
        pytest.skip("Database urban_flood_db does not exist yet; run `python scripts/verify_backend.py --migrate`.")

    existing_tables = {t["table"] for t in report["tables"]}
    missing = [t for t in REQUIRED_TABLES if t not in existing_tables]
    assert not missing, f"Missing required tables in urban_flood_db: {missing}"
