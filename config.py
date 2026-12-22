"""Environment-driven application configuration."""

from __future__ import annotations

import logging
import os
import secrets
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

logger = logging.getLogger(__name__)


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_int(name: str, value: str | None, default: int, min_val: int | None = None, max_val: int | None = None) -> int:
    if value is None or value.strip() == "":
        parsed = default
    else:
        try:
            parsed = int(value.strip())
        except ValueError as exc:
            raise ValueError(f"Invalid integer value for environment variable '{name}': {value!r}") from exc
    if min_val is not None and parsed < min_val:
        raise ValueError(f"Environment variable '{name}' must be >= {min_val} (got {parsed}).")
    if max_val is not None and parsed > max_val:
        raise ValueError(f"Environment variable '{name}' must be <= {max_val} (got {parsed}).")
    return parsed


def _as_list(value: str | None, default: list[str]) -> list[str]:
    if not value:
        return default
    return [item.strip() for item in value.split(",") if item.strip()]


class BaseConfig:
    """Shared configuration defaults across all environments."""

    ENV_NAME: str = "base"
    DEBUG: bool = False
    TESTING: bool = False

    SECRET_KEY: str = os.environ.get("SECRET_KEY", "")
    JSON_SORT_KEYS: bool = False

    # MySQL 8.0 / MariaDB settings (supports both MYSQL_* and legacy DB_* aliases)
    DB_HOST: str = os.environ.get("MYSQL_HOST") or os.environ.get("DB_HOST") or "localhost"
    DB_PORT: int = _as_int(
        "MYSQL_PORT/DB_PORT",
        os.environ.get("MYSQL_PORT") or os.environ.get("DB_PORT"),
        3306,
        min_val=1,
        max_val=65535,
    )
    DB_NAME: str = os.environ.get("MYSQL_DATABASE") or os.environ.get("DB_NAME") or "urban_flood_db"
    DB_USER: str = os.environ.get("MYSQL_USER") or os.environ.get("DB_USER") or "root"
    DB_PASSWORD: str = os.environ.get("MYSQL_PASSWORD") or os.environ.get("DB_PASSWORD") or ""
    DB_COLLATION: str = os.environ.get("MYSQL_COLLATION") or os.environ.get("DB_COLLATION") or ""
    DB_POOL_NAME: str = os.environ.get("DB_POOL_NAME", "urban_flood_pool")
    DB_POOL_SIZE: int = _as_int("DB_POOL_SIZE", os.environ.get("DB_POOL_SIZE"), 5, min_val=1, max_val=32)
    DB_CONNECT_TIMEOUT: int = _as_int("DB_CONNECT_TIMEOUT", os.environ.get("DB_CONNECT_TIMEOUT"), 5, min_val=1, max_val=60)

    # Security / auth
    TOKEN_MAX_AGE_SECONDS: int = _as_int("TOKEN_MAX_AGE_SECONDS", os.environ.get("TOKEN_MAX_AGE_SECONDS"), 28800, min_val=60)
    REQUIRE_AUTH_FOR_READS: bool = _as_bool(os.environ.get("REQUIRE_AUTH_FOR_READS"), False)
    CORS_ORIGINS: list[str] = _as_list(
        os.environ.get("CORS_ORIGINS"),
        ["http://127.0.0.1:5000", "http://localhost:5000"],
    )
    SESSION_COOKIE_HTTPONLY: bool = True
    SESSION_COOKIE_SAMESITE: str = "Lax"
    SESSION_COOKIE_SECURE: bool = _as_bool(os.environ.get("SESSION_COOKIE_SECURE"), False)
    SESSION_COOKIE_NAME: str = os.environ.get("SESSION_COOKIE_NAME", "ufn_session")
    REMEMBER_ME_DAYS: int = _as_int("REMEMBER_ME_DAYS", os.environ.get("REMEMBER_ME_DAYS"), 14, min_val=1, max_val=90)
    PERMANENT_SESSION_LIFETIME: timedelta = timedelta(days=REMEMBER_ME_DAYS)
    CSRF_ENABLED: bool = _as_bool(os.environ.get("CSRF_ENABLED"), True)
    MAX_CONTENT_LENGTH: int = 2 * 1024 * 1024  # 2 MiB JSON payload cap

    # Weather external integration
    WEATHER_EXTERNAL_ENABLED: bool = _as_bool(os.environ.get("WEATHER_EXTERNAL_ENABLED"), False)
    WEATHER_API_URL: str = os.environ.get("WEATHER_API_URL", "https://api.open-meteo.com/v1/forecast")
    WEATHER_REQUEST_TIMEOUT: int = _as_int("WEATHER_REQUEST_TIMEOUT", os.environ.get("WEATHER_REQUEST_TIMEOUT"), 5, min_val=1, max_val=30)

    # Server / logging
    HOST: str = os.environ.get("HOST", "127.0.0.1")
    PORT: int = _as_int("PORT", os.environ.get("PORT"), 5000, min_val=1, max_val=65535)
    LOG_LEVEL: str = os.environ.get("LOG_LEVEL", "INFO").upper()

    # Migrations directory
    MIGRATIONS_DIR: Path = BASE_DIR / "database" / "migrations"

    @classmethod
    def validate(cls) -> None:
        """Validate critical config invariants; subclasses tighten for production."""
        if not cls.SECRET_KEY:
            cls.SECRET_KEY = secrets.token_hex(32)
            if not cls.TESTING:
                logger.warning(
                    "SECRET_KEY is not set; using an ephemeral key. Set SECRET_KEY in .env for persistent tokens."
                )


class DevelopmentConfig(BaseConfig):
    ENV_NAME = "development"
    DEBUG = True


class TestingConfig(BaseConfig):
    ENV_NAME = "testing"
    TESTING = True
    DEBUG = False
    SECRET_KEY = os.environ.get("SECRET_KEY") or "test-only-ephemeral-secret-key-not-for-prod"
    WEATHER_EXTERNAL_ENABLED = False


class ProductionConfig(BaseConfig):
    ENV_NAME = "production"
    DEBUG = False
    SESSION_COOKIE_SECURE = True

    @classmethod
    def validate(cls) -> None:
        if cls.DEBUG:
            raise RuntimeError("Production configuration must never run with DEBUG=True.")
        if not cls.SECRET_KEY or len(cls.SECRET_KEY) < 32:
            raise RuntimeError("Production requires SECRET_KEY with at least 32 characters.")
        if not cls.DB_PASSWORD:
            raise RuntimeError("Production requires MYSQL_PASSWORD (or DB_PASSWORD) to be configured.")


CONFIG_MAP: dict[str, type[BaseConfig]] = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def get_config(env_name: str | None = None) -> type[BaseConfig]:
    name = (env_name or os.environ.get("FLASK_ENV") or "development").strip().lower()
    return CONFIG_MAP.get(name, DevelopmentConfig)
