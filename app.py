"""Urban Flood Nowcasting System - Flask Application Factory and CLI."""

from __future__ import annotations

import getpass
import json
import logging
import os

import click
from flask import Flask
from flask_cors import CORS

from config import get_config
from database.connection import DatabaseManager, init_db
from database.migrate import inspect_database, run_migrations
from database.seed import seed_reference_data
from routes import register_blueprints
from services.admin_service import AdminService
from utils.csrf import register_csrf_protection
from utils.exceptions import register_error_handlers
from utils.responses import FloodJSONProvider, success_response
from utils.security import register_security_headers


def _configure_logging(level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def _register_cli(app: Flask) -> None:
    @app.cli.command("db-inspect")
    def db_inspect_cmd() -> None:
        """Inspect urban_flood_db tables, foreign keys, indexes, and applied migrations."""
        db: DatabaseManager = app.extensions["db_manager"]
        report = inspect_database(db)
        click.echo(json.dumps(report, indent=2, default=str))

    @app.cli.command("db-migrate")
    def db_migrate_cmd() -> None:
        """Apply pending non-destructive SQL migrations to urban_flood_db."""
        db: DatabaseManager = app.extensions["db_manager"]
        result = run_migrations(db, app.config["MIGRATIONS_DIR"])
        click.echo(json.dumps(result, indent=2))

    @app.cli.command("db-seed")
    @click.option("--telemetry", is_flag=True, help="Also insert sample rainfall, drainage, and weather records.")
    def db_seed_cmd(telemetry: bool) -> None:
        """Insert idempotent sample monitoring locations (preserves existing records)."""
        db: DatabaseManager = app.extensions["db_manager"]
        result = seed_reference_data(db, include_telemetry=telemetry)
        click.echo(json.dumps(result, indent=2))

    @app.cli.command("create-admin")
    @click.option("--username", required=True, help="Admin username (3-64 chars).")
    @click.option("--email", required=True, help="Admin email address.")
    @click.option("--full-name", required=True, help="Admin full name.")
    def create_admin_cmd(username: str, email: str, full_name: str) -> None:
        """Create an administrator account securely without hardcoded passwords."""
        password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD") or getpass.getpass("Admin password (min 8 chars): ")
        db: DatabaseManager = app.extensions["db_manager"]
        user = AdminService(db).create_user(
            username=username,
            email=email,
            password=password,
            full_name=full_name,
            role="admin",
            actor_id=None,
            req_meta={"ip_address": "127.0.0.1", "user_agent": "flask-cli"},
        )
        click.echo(json.dumps(user, indent=2, default=str))


def create_app(env_name: str | None = None, db_manager: DatabaseManager | None = None) -> Flask:
    """Create and configure the modular Flask application."""
    cfg_cls = get_config(env_name)
    cfg_cls.validate()
    _configure_logging(cfg_cls.LOG_LEVEL)

    app = Flask(__name__)
    app.json = FloodJSONProvider(app)
    app.config.from_object(cfg_cls)

    CORS(
        app,
        resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}},
        supports_credentials=True,
    )

    if db_manager is not None:
        app.extensions["db_manager"] = db_manager
    else:
        init_db(app)

    register_security_headers(app)
    register_csrf_protection(app)
    register_error_handlers(app)
    register_blueprints(app)
    _register_cli(app)

    @app.route("/api/v1", methods=["GET"])
    def api_index():
        return success_response(
            data={
                "name": "Urban Flood Nowcasting System API",
                "phase": "3 - Authentication and UI Design System",
                "version": "1.0.0",
                "health": "/api/v1/health",
                "api_prefix": "/api/v1",
            },
            message="API is running.",
        )

    return app


app = create_app()


if __name__ == "__main__":
    app.run(
        host=app.config["HOST"],
        port=app.config["PORT"],
        debug=app.config["DEBUG"],
    )
