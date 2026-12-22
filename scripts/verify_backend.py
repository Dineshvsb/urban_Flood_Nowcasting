"""Standalone backend & MySQL 8.0 verification CLI.

Usage:
    python scripts/verify_backend.py --inspect
    python scripts/verify_backend.py --migrate --seed
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app
from database.migrate import inspect_database, run_migrations
from database.seed import seed_reference_data
from utils.exceptions import DatabaseError


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify MySQL 8.0 connectivity and run safe migrations.")
    parser.add_argument("--inspect", action="store_true", help="Inspect urban_flood_db schema (read-only).")
    parser.add_argument("--migrate", action="store_true", help="Run non-destructive SQL migrations.")
    parser.add_argument("--seed", action="store_true", help="Insert idempotent sample locations.")
    parser.add_argument("--telemetry", action="store_true", help="Include sample telemetry when seeding.")
    args = parser.parse_args()

    flask_app = create_app()
    db = flask_app.extensions["db_manager"]

    print(f"Target MySQL: {flask_app.config['DB_HOST']}:{flask_app.config['DB_PORT']}/{flask_app.config['DB_NAME']}")
    print(f"MySQL User  : {flask_app.config['DB_USER']}")

    try:
        report = inspect_database(db)
    except DatabaseError as exc:
        print(f"ERROR: {exc.message} (details={exc.details})")
        print("Hint : Copy .env.example to .env and set MYSQL_USER / MYSQL_PASSWORD for your MySQL 8.0 instance.")
        return 1

    print("\n=== Initial Database Inspection ===")
    print(json.dumps(report, indent=2, default=str))

    if args.migrate:
        print("\n=== Applying Non-Destructive Migrations ===")
        mig_result = run_migrations(db, flask_app.config["MIGRATIONS_DIR"])
        print(json.dumps(mig_result, indent=2))

    if args.seed:
        print("\n=== Seeding Reference Data (INSERT IGNORE) ===")
        seed_result = seed_reference_data(db, include_telemetry=args.telemetry)
        print(json.dumps(seed_result, indent=2))

    if args.migrate or args.seed:
        print("\n=== Post-Action Database Inspection ===")
        print(json.dumps(inspect_database(db), indent=2, default=str))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
