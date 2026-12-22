"""Pooled MySQL 8.0 connection and transaction manager."""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Any, Generator

import mysql.connector
from flask import Flask, current_app
from mysql.connector import Error as MySQLError
from mysql.connector import pooling

from utils.exceptions import DatabaseError

logger = logging.getLogger(__name__)


class DatabaseManager:
    """Thread-safe MySQL 8.0 connection pool with explicit transaction support."""

    def __init__(self, config: dict[str, Any]) -> None:
        self._config = dict(config)
        self._pool: pooling.MySQLConnectionPool | None = None

    @property
    def db_name(self) -> str:
        return str(self._config.get("database", "urban_flood_db"))

    def _build_pool_args(self, include_database: bool = True) -> dict[str, Any]:
        args: dict[str, Any] = {
            "host": self._config["host"],
            "port": int(self._config["port"]),
            "user": self._config["user"],
            "password": self._config["password"],
            "connection_timeout": int(self._config.get("connection_timeout", 5)),
            "charset": "utf8mb4",
            "use_pure": True,
            "autocommit": False,
        }
        # Only set collation explicitly if configured; avoids crashing on MariaDB (no utf8mb4_0900_ai_ci).
        collation = self._config.get("collation")
        if collation:
            args["collation"] = collation
        if include_database and self._config.get("database"):
            args["database"] = self._config["database"]
        return args

    def _ensure_pool(self) -> pooling.MySQLConnectionPool:
        if self._pool is None:
            pool_name = str(self._config.get("pool_name", "urban_flood_pool"))
            pool_size = max(1, min(int(self._config.get("pool_size", 5)), 32))
            try:
                self._pool = pooling.MySQLConnectionPool(
                    pool_name=pool_name,
                    pool_size=pool_size,
                    pool_reset_session=True,
                    **self._build_pool_args(include_database=True),
                )
            except MySQLError as exc:
                logger.error("Failed to initialize MySQL connection pool (errno=%s): %s", exc.errno, exc.msg)
                raise DatabaseError(
                    "Unable to connect to MySQL database pool.",
                    details={"errno": exc.errno},
                ) from exc
        return self._pool

    def open_raw_connection(self, include_database: bool = True):
        """Open a single unpooled connection (used for schema inspection/migrations)."""
        try:
            return mysql.connector.connect(**self._build_pool_args(include_database=include_database))
        except MySQLError as exc:
            logger.error("Failed to open MySQL connection (errno=%s): %s", exc.errno, exc.msg)
            raise DatabaseError(
                "Unable to connect to MySQL server.",
                details={"errno": exc.errno},
            ) from exc

    @contextmanager
    def connection(self) -> Generator[Any, None, None]:
        """Borrow a pooled connection and always return it to the pool."""
        pool = self._ensure_pool()
        conn = None
        try:
            conn = pool.get_connection()
            if not conn.is_connected():
                conn.reconnect(attempts=2, delay=0.5)
            yield conn
        except MySQLError as exc:
            logger.error("MySQL connection error (errno=%s): %s", exc.errno, exc.msg)
            raise DatabaseError(
                "Database connection error occurred.",
                details={"errno": exc.errno},
            ) from exc
        finally:
            if conn is not None:
                try:
                    conn.close()
                except MySQLError:
                    pass

    @contextmanager
    def cursor(self, dictionary: bool = True) -> Generator[Any, None, None]:
        """Yield a read cursor without leaving open transactions behind."""
        with self.connection() as conn:
            cur = conn.cursor(dictionary=dictionary)
            try:
                yield cur
            except MySQLError as exc:
                logger.error("MySQL query error (errno=%s): %s", exc.errno, exc.msg)
                raise DatabaseError(
                    "Database query failed.",
                    details={"errno": exc.errno},
                ) from exc
            finally:
                cur.close()
                try:
                    conn.rollback()
                except MySQLError:
                    pass

    @contextmanager
    def transaction(self, dictionary: bool = True) -> Generator[Any, None, None]:
        """Execute one or more statements atomically; commit on success, rollback on error."""
        with self.connection() as conn:
            cur = conn.cursor(dictionary=dictionary)
            try:
                if not conn.in_transaction:
                    conn.start_transaction()
                yield cur
                conn.commit()
            except MySQLError as exc:
                conn.rollback()
                logger.error("MySQL transaction rolled back (errno=%s): %s", exc.errno, exc.msg)
                raise DatabaseError(
                    "Database transaction failed and was rolled back.",
                    details={"errno": exc.errno},
                ) from exc
            except Exception:
                conn.rollback()
                raise
            finally:
                cur.close()

    def ping(self) -> dict[str, Any]:
        """Verify live MySQL connectivity and return server version metadata."""
        try:
            with self.cursor(dictionary=True) as cur:
                cur.execute("SELECT VERSION() AS version, DATABASE() AS database_name")
                row = cur.fetchone() or {}
            return {
                "connected": True,
                "database": row.get("database_name") or self.db_name,
                "mysql_version": row.get("version"),
            }
        except DatabaseError as exc:
            return {
                "connected": False,
                "database": self.db_name,
                "error": exc.message,
                "errno": (exc.details or {}).get("errno"),
            }

    def close(self) -> None:
        self._pool = None


def init_db(app: Flask) -> DatabaseManager:
    """Attach a DatabaseManager instance to Flask app extensions."""
    db_config = {
        "host": app.config["DB_HOST"],
        "port": app.config["DB_PORT"],
        "database": app.config["DB_NAME"],
        "user": app.config["DB_USER"],
        "password": app.config["DB_PASSWORD"],
        "collation": app.config.get("DB_COLLATION", ""),
        "pool_name": app.config["DB_POOL_NAME"],
        "pool_size": app.config["DB_POOL_SIZE"],
        "connection_timeout": app.config["DB_CONNECT_TIMEOUT"],
    }
    manager = app.extensions.get("db_manager")
    if manager is None:
        manager = DatabaseManager(db_config)
        app.extensions["db_manager"] = manager
    return manager


def get_db() -> DatabaseManager:
    """Fetch the active application's DatabaseManager."""
    return current_app.extensions["db_manager"]
