"""Centralized blueprint registration with duplicate-route detection."""

from __future__ import annotations

from flask import Flask

from routes.admin_bp import admin_bp
from routes.alerts_bp import alerts_bp
from routes.dashboard_api_bp import dashboard_api_bp
from routes.dashboard_bp import dashboard_bp
from routes.drainage_bp import drainage_bp
from routes.health_bp import health_bp
from routes.locations_bp import locations_bp
from routes.predictions_bp import predictions_bp
from routes.rainfall_bp import rainfall_bp
from routes.weather_bp import weather_bp
from routes.web_bp import web_bp

ALL_BLUEPRINTS = (
    web_bp,
    health_bp,
    dashboard_api_bp,
    dashboard_bp,
    locations_bp,
    rainfall_bp,
    drainage_bp,
    predictions_bp,
    alerts_bp,
    weather_bp,
    admin_bp,
)


def register_blueprints(app: Flask) -> None:
    """Register all API v1 blueprints and assert zero duplicate (rule, method) routes."""
    for bp in ALL_BLUEPRINTS:
        app.register_blueprint(bp)

    seen: dict[tuple[str, str], str] = {}
    duplicates: list[str] = []
    for rule in app.url_map.iter_rules():
        if rule.endpoint == "static":
            continue
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            key = (rule.rule, method)
            if key in seen:
                duplicates.append(f"{method} {rule.rule} ({seen[key]} vs {rule.endpoint})")
            else:
                seen[key] = rule.endpoint

    if duplicates:
        raise RuntimeError(f"Duplicate Flask routes detected: {', '.join(duplicates)}")
