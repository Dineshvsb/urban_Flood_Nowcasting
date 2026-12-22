"""Non-destructive MySQL 8.0 / MariaDB 10.11 schema inspector and versioned migration runner."""

from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from typing import Any

from database.connection import DatabaseManager

logger = logging.getLogger(__name__)

REQUIRED_TABLES: tuple[str, ...] = (
    "users",
    "locations",
    "rainfall_data",
    "drainage_data",
    "flood_predictions",
    "flood_alerts",
    "flood_history",
    "admin_logs",
)

SUPPLEMENTAL_TABLES: tuple[str, ...] = (
    "weather_observations",
    "alert_notifications",
    "system_config",
    "schema_migrations",
)

# Data-seeding migrations are excluded during schema-only repairs so no unrequested rows are inserted.
DATA_SEED_MIGRATIONS: frozenset[str] = frozenset({"005"})

VALID_DB_NAME_RE = re.compile(r"^[A-Za-z0-9_]+$")


def split_sql_statements(sql_text: str) -> list[str]:
    """Quote-aware SQL statement splitter (ignores semicolons inside strings and line comments)."""
    statements: list[str] = []
    buf: list[str] = []
    in_quote: str | None = None
    in_line_comment = False
    i = 0
    n = len(sql_text)
    while i < n:
        ch = sql_text[i]
        nxt = sql_text[i + 1] if i + 1 < n else ""
        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
                buf.append(ch)
            i += 1
            continue
        if in_quote:
            buf.append(ch)
            if ch == "\\" and nxt:
                buf.append(nxt)
                i += 2
                continue
            if ch == in_quote:
                if nxt == in_quote:  # SQL doubled quote escape
                    buf.append(nxt)
                    i += 2
                    continue
                in_quote = None
            i += 1
            continue
        if ch == "-" and nxt == "-":
            in_line_comment = True
            i += 2
            continue
        if ch in ("'", '"', "`"):
            in_quote = ch
            buf.append(ch)
            i += 1
            continue
        if ch == ";":
            stmt = "".join(buf).strip()
            if stmt:
                statements.append(stmt)
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        statements.append(tail)
    return statements


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def ensure_database_exists(db: DatabaseManager) -> None:
    """Create the target database if absent without modifying any existing database."""
    if not VALID_DB_NAME_RE.match(db.db_name):
        raise ValueError(f"Unsafe database name rejected: {db.db_name!r}")
    conn = db.open_raw_connection(include_database=False)
    cur = conn.cursor()
    try:
        cur.execute(
            f"CREATE DATABASE IF NOT EXISTS `{db.db_name}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )
        conn.commit()
    finally:
        cur.close()
        conn.close()


def _column_exists(cur: Any, db_name: str, table: str, column: str) -> bool:
    cur.execute(
        "SELECT COUNT(*) AS cnt FROM INFORMATION_SCHEMA.COLUMNS "
        "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND COLUMN_NAME = %s",
        (db_name, table, column),
    )
    return int((cur.fetchone() or {}).get("cnt", 0)) > 0


def _table_exists(cur: Any, db_name: str, table: str) -> bool:
    cur.execute(
        "SELECT COUNT(*) AS cnt FROM INFORMATION_SCHEMA.TABLES "
        "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s",
        (db_name, table),
    )
    return int((cur.fetchone() or {}).get("cnt", 0)) > 0


def _get_column_type(cur: Any, db_name: str, table: str, column: str, fallback: str = "BIGINT UNSIGNED") -> str:
    cur.execute(
        "SELECT COLUMN_TYPE FROM INFORMATION_SCHEMA.COLUMNS "
        "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND COLUMN_NAME = %s",
        (db_name, table, column),
    )
    row = cur.fetchone()
    if row and row.get("COLUMN_TYPE"):
        return str(row["COLUMN_TYPE"])
    return fallback


def ensure_supplemental_tables(cur: Any, db_name: str) -> list[str]:
    """Create supplemental tables with FK types dynamically matching existing users.id / locations.id."""
    user_id_type = _get_column_type(cur, db_name, "users", "id")
    loc_id_type = _get_column_type(cur, db_name, "locations", "id")
    alert_id_type = _get_column_type(cur, db_name, "flood_alerts", "id")
    created: list[str] = []

    ddls: list[tuple[str, str]] = [
        (
            "weather_observations",
            f"""
            CREATE TABLE IF NOT EXISTS `{db_name}`.`weather_observations` (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
                location_id {loc_id_type} NOT NULL,
                temperature_c DECIMAL(5, 2) NULL,
                humidity_pct DECIMAL(5, 2) NULL,
                pressure_hpa DECIMAL(7, 2) NULL,
                wind_speed_kmh DECIMAL(6, 2) NULL,
                wind_direction_deg SMALLINT UNSIGNED NULL,
                cloud_cover_pct DECIMAL(5, 2) NULL,
                condition_text VARCHAR(100) NULL,
                source ENUM('open-meteo', 'openweather', 'sensor', 'manual', 'simulated') NOT NULL DEFAULT 'manual',
                observed_at DATETIME NOT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (id),
                KEY idx_weather_loc_time (location_id, observed_at DESC),
                KEY idx_weather_observed_at (observed_at DESC),
                CONSTRAINT fk_weather_location FOREIGN KEY (location_id) REFERENCES `{db_name}`.`locations` (id)
                    ON DELETE RESTRICT ON UPDATE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """,
        ),
        (
            "alert_notifications",
            f"""
            CREATE TABLE IF NOT EXISTS `{db_name}`.`alert_notifications` (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
                alert_id {alert_id_type} NOT NULL,
                recipient_user_id {user_id_type} NULL,
                channel ENUM('dashboard', 'email', 'sms', 'webhook') NOT NULL DEFAULT 'dashboard',
                target VARCHAR(255) NULL,
                delivery_status ENUM('pending', 'sent', 'failed', 'read') NOT NULL DEFAULT 'pending',
                is_read TINYINT(1) NOT NULL DEFAULT 0,
                read_at DATETIME NULL,
                error_message VARCHAR(500) NULL,
                sent_at DATETIME NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (id),
                KEY idx_notif_alert (alert_id),
                KEY idx_notif_status (delivery_status, created_at DESC),
                CONSTRAINT fk_notif_alert FOREIGN KEY (alert_id) REFERENCES `{db_name}`.`flood_alerts` (id)
                    ON DELETE CASCADE ON UPDATE CASCADE,
                CONSTRAINT fk_notif_user FOREIGN KEY (recipient_user_id) REFERENCES `{db_name}`.`users` (id)
                    ON DELETE SET NULL ON UPDATE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """,
        ),
        (
            "system_config",
            f"""
            CREATE TABLE IF NOT EXISTS `{db_name}`.`system_config` (
                config_key VARCHAR(100) NOT NULL,
                config_value TEXT NOT NULL,
                value_type ENUM('string', 'int', 'float', 'bool', 'json') NOT NULL DEFAULT 'string',
                description VARCHAR(255) NULL,
                updated_by {user_id_type} NULL,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                PRIMARY KEY (config_key),
                CONSTRAINT fk_system_config_updated_by FOREIGN KEY (updated_by) REFERENCES `{db_name}`.`users` (id)
                    ON DELETE SET NULL ON UPDATE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """,
        ),
    ]
    for table, ddl in ddls:
        if not _table_exists(cur, db_name, table):
            cur.execute(ddl)
            created.append(table)
    return created


def ensure_additive_columns(cur: Any, db_name: str) -> list[str]:
    """Safely add missing application columns to both modern and legacy urban_flood_db tables.

    Preserves every existing column and row; never drops, renames, or truncates data.
    """
    rain_id_type = _get_column_type(cur, db_name, "rainfall_data", "id")
    drain_id_type = _get_column_type(cur, db_name, "drainage_data", "id")
    pred_id_type = _get_column_type(cur, db_name, "flood_predictions", "id")
    user_id_type = _get_column_type(cur, db_name, "users", "id")

    additions: list[tuple[str, str, str]] = [
        # users (reconciles legacy XAMPP schema containing `password` + enum('admin','user'))
        ("users", "password_hash", "VARCHAR(255) NULL"),
        ("users", "is_active", "TINYINT(1) NOT NULL DEFAULT 1"),
        ("users", "last_login_at", "DATETIME NULL"),
        ("users", "updated_at", "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
        # locations (reconciles legacy `area_name`, `city`)
        ("locations", "code", "VARCHAR(32) NULL"),
        ("locations", "name", "VARCHAR(120) NULL"),
        ("locations", "district", "VARCHAR(120) NULL"),
        ("locations", "elevation_m", "DECIMAL(7, 2) NOT NULL DEFAULT 0.00"),
        ("locations", "impervious_ratio", "DECIMAL(4, 3) NOT NULL DEFAULT 0.650"),
        ("locations", "drainage_capacity_lps", "DECIMAL(12, 2) NOT NULL DEFAULT 1000.00"),
        ("locations", "warning_water_level_cm", "DECIMAL(7, 2) NOT NULL DEFAULT 30.00"),
        ("locations", "critical_water_level_cm", "DECIMAL(7, 2) NOT NULL DEFAULT 60.00"),
        ("locations", "population_exposed", "INT UNSIGNED NOT NULL DEFAULT 0"),
        ("locations", "is_active", "TINYINT(1) NOT NULL DEFAULT 1"),
        ("locations", "created_at", "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP"),
        ("locations", "updated_at", "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
        # rainfall_data (reconciles legacy `rainfall_mm`)
        ("rainfall_data", "rainfall_mm_hr", "DECIMAL(8, 2) NOT NULL DEFAULT 0.00"),
        ("rainfall_data", "rainfall_1h_mm", "DECIMAL(8, 2) NOT NULL DEFAULT 0.00"),
        ("rainfall_data", "rainfall_3h_mm", "DECIMAL(8, 2) NOT NULL DEFAULT 0.00"),
        ("rainfall_data", "rainfall_24h_mm", "DECIMAL(8, 2) NOT NULL DEFAULT 0.00"),
        ("rainfall_data", "duration_min", "INT UNSIGNED NOT NULL DEFAULT 60"),
        ("rainfall_data", "source", "ENUM('sensor', 'radar', 'api', 'manual', 'simulated') NOT NULL DEFAULT 'sensor'"),
        ("rainfall_data", "remarks", "VARCHAR(500) NULL"),
        ("rainfall_data", "created_by", f"{user_id_type} NULL"),
        ("rainfall_data", "created_at", "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP"),
        # drainage_data (reconciles legacy `water_level`, `flow_rate`, `blockage_status`)
        ("drainage_data", "water_level_cm", "DECIMAL(8, 2) NOT NULL DEFAULT 0.00"),
        ("drainage_data", "flow_rate_lps", "DECIMAL(12, 2) NOT NULL DEFAULT 0.00"),
        ("drainage_data", "capacity_utilization_pct", "DECIMAL(6, 2) NOT NULL DEFAULT 0.00"),
        ("drainage_data", "blockage_pct", "DECIMAL(5, 2) NOT NULL DEFAULT 0.00"),
        ("drainage_data", "blockage_status", "ENUM('clear', 'partial', 'blocked') NOT NULL DEFAULT 'clear'"),
        ("drainage_data", "pump_status", "ENUM('off', 'auto', 'active', 'fault', 'maintenance') NOT NULL DEFAULT 'auto'"),
        ("drainage_data", "sensor_status", "ENUM('online', 'degraded', 'offline', 'maintenance') NOT NULL DEFAULT 'online'"),
        ("drainage_data", "remarks", "VARCHAR(500) NULL"),
        ("drainage_data", "created_by", f"{user_id_type} NULL"),
        ("drainage_data", "created_at", "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP"),
        # flood_predictions (reconciles legacy `flood_probability`, `predicted_at`)
        ("flood_predictions", "rainfall_data_id", f"{rain_id_type} NULL"),
        ("flood_predictions", "drainage_data_id", f"{drain_id_type} NULL"),
        ("flood_predictions", "horizon_minutes", "SMALLINT UNSIGNED NOT NULL DEFAULT 60"),
        ("flood_predictions", "runoff_index", "DECIMAL(8, 4) NOT NULL DEFAULT 0.0000"),
        ("flood_predictions", "coupling_score", "DECIMAL(6, 4) NOT NULL DEFAULT 0.0000"),
        ("flood_predictions", "predicted_water_depth_cm", "DECIMAL(8, 2) NOT NULL DEFAULT 0.00"),
        ("flood_predictions", "overflow_probability", "DECIMAL(5, 4) NOT NULL DEFAULT 0.0000"),
        ("flood_predictions", "model_version", "VARCHAR(64) NOT NULL DEFAULT 'prototype-coupling-v1'"),
        ("flood_predictions", "confidence_score", "DECIMAL(5, 4) NULL"),
        ("flood_predictions", "features_json", "JSON NULL"),
        ("flood_predictions", "predicted_for", "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP"),
        ("flood_predictions", "created_by", f"{user_id_type} NULL"),
        ("flood_predictions", "created_at", "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP"),
        # flood_alerts (reconciles legacy `alert_message`)
        ("flood_alerts", "prediction_id", f"{pred_id_type} NULL"),
        ("flood_alerts", "rainfall_data_id", f"{rain_id_type} NULL"),
        ("flood_alerts", "drainage_data_id", f"{drain_id_type} NULL"),
        ("flood_alerts", "alert_type", "VARCHAR(64) NOT NULL DEFAULT 'high_flood_probability'"),
        ("flood_alerts", "title", "VARCHAR(160) NOT NULL DEFAULT ''"),
        ("flood_alerts", "message", "TEXT NULL"),
        ("flood_alerts", "trigger_reason", "VARCHAR(500) NULL"),
        ("flood_alerts", "status", "ENUM('active', 'acknowledged', 'resolved', 'dismissed') NOT NULL DEFAULT 'active'"),
        ("flood_alerts", "triggered_at", "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP"),
        ("flood_alerts", "acknowledged_by", f"{user_id_type} NULL"),
        ("flood_alerts", "acknowledged_at", "DATETIME NULL"),
        ("flood_alerts", "resolved_by", f"{user_id_type} NULL"),
        ("flood_alerts", "resolved_at", "DATETIME NULL"),
        ("flood_alerts", "resolution_note", "TEXT NULL"),
        ("flood_alerts", "updated_at", "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
        # flood_history (reconciles legacy `rainfall_mm`, `flood_depth`, `incident_date`, `description`)
        ("flood_history", "event_date", "DATE NULL"),
        ("flood_history", "peak_rainfall_mm_hr", "DECIMAL(8, 2) NOT NULL DEFAULT 0.00"),
        ("flood_history", "total_rainfall_mm", "DECIMAL(8, 2) NOT NULL DEFAULT 0.00"),
        ("flood_history", "peak_water_depth_cm", "DECIMAL(8, 2) NOT NULL DEFAULT 0.00"),
        ("flood_history", "duration_minutes", "INT UNSIGNED NOT NULL DEFAULT 0"),
        ("flood_history", "severity", "ENUM('minor', 'moderate', 'severe', 'catastrophic') NOT NULL DEFAULT 'moderate'"),
        ("flood_history", "affected_area_sqkm", "DECIMAL(8, 3) NULL"),
        ("flood_history", "casualties", "INT UNSIGNED NOT NULL DEFAULT 0"),
        ("flood_history", "damage_estimate_usd", "DECIMAL(14, 2) NULL"),
        ("flood_history", "notes", "TEXT NULL"),
        ("flood_history", "source", "VARCHAR(100) NULL"),
        ("flood_history", "created_by", f"{user_id_type} NULL"),
        ("flood_history", "created_at", "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP"),
        # admin_logs
        ("admin_logs", "entity_type", "VARCHAR(64) NOT NULL DEFAULT 'system'"),
        ("admin_logs", "entity_id", "VARCHAR(64) NULL"),
        ("admin_logs", "details_json", "JSON NULL"),
        ("admin_logs", "ip_address", "VARCHAR(45) NULL"),
        ("admin_logs", "user_agent", "VARCHAR(255) NULL"),
        ("admin_logs", "status", "ENUM('success', 'failure') NOT NULL DEFAULT 'success'"),
        # alert_notifications
        ("alert_notifications", "is_read", "TINYINT(1) NOT NULL DEFAULT 0"),
        ("alert_notifications", "read_at", "DATETIME NULL"),
    ]
    applied_cols: list[str] = []
    for table, col, ddl in additions:
        if _table_exists(cur, db_name, table) and not _column_exists(cur, db_name, table, col):
            cur.execute(f"ALTER TABLE `{db_name}`.`{table}` ADD COLUMN `{col}` {ddl}")
            applied_cols.append(f"{table}.{col}")

    # Safely widen legacy users.role enum and add safe defaults on legacy NOT NULL columns without defaults.
    if _table_exists(cur, db_name, "users"):
        cur.execute(
            "SELECT COLUMN_TYPE FROM INFORMATION_SCHEMA.COLUMNS "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'users' AND COLUMN_NAME = 'role'",
            (db_name,),
        )
        role_row = cur.fetchone()
        if role_row and "'operator'" not in str(role_row.get("COLUMN_TYPE", "")):
            cur.execute(
                f"ALTER TABLE `{db_name}`.`users` "
                "MODIFY COLUMN `role` ENUM('admin', 'operator', 'viewer', 'user') NOT NULL DEFAULT 'viewer'"
            )
            applied_cols.append("users.role(widened)")
        if _column_exists(cur, db_name, "users", "password"):
            cur.execute(
                f"ALTER TABLE `{db_name}`.`users` "
                "MODIFY COLUMN `password` VARCHAR(255) NOT NULL DEFAULT ''"
            )

    if _table_exists(cur, db_name, "locations"):
        if _column_exists(cur, db_name, "locations", "area_name"):
            cur.execute(
                f"ALTER TABLE `{db_name}`.`locations` "
                "MODIFY COLUMN `area_name` VARCHAR(100) NOT NULL DEFAULT ''"
            )
        if _column_exists(cur, db_name, "locations", "city"):
            cur.execute(
                f"ALTER TABLE `{db_name}`.`locations` "
                "MODIFY COLUMN `city` VARCHAR(100) NOT NULL DEFAULT ''"
            )

    if _table_exists(cur, db_name, "rainfall_data") and _column_exists(cur, db_name, "rainfall_data", "rainfall_mm"):
        cur.execute(
            f"ALTER TABLE `{db_name}`.`rainfall_data` "
            "MODIFY COLUMN `rainfall_mm` FLOAT NOT NULL DEFAULT 0"
        )

    return applied_cols


def ensure_additive_indexes(cur: Any, db_name: str) -> list[str]:
    """Safely add performance indexes if absent (compatible with MySQL 8.0 and MariaDB 10.11)."""
    indexes: list[tuple[str, str, str]] = [
        ("users", "idx_users_role_active", "(role, is_active)"),
        ("locations", "uq_locations_code", "(code)"),
        ("locations", "idx_locations_active", "(is_active)"),
        ("rainfall_data", "idx_rainfall_loc_time", "(location_id, recorded_at DESC)"),
        ("drainage_data", "idx_drainage_loc_time", "(location_id, recorded_at DESC)"),
        ("drainage_data", "idx_drainage_blockage", "(blockage_status, recorded_at DESC)"),
        ("flood_predictions", "idx_pred_loc_created", "(location_id, created_at DESC)"),
        ("flood_alerts", "idx_alerts_status_severity", "(status, severity, triggered_at DESC)"),
        ("flood_alerts", "idx_alerts_type_status", "(location_id, alert_type, status)"),
        ("alert_notifications", "idx_notif_channel_read", "(channel, is_read, created_at DESC)"),
        ("flood_history", "idx_history_loc_date", "(location_id, event_date DESC)"),
        ("admin_logs", "idx_admin_logs_user_time", "(user_id, created_at DESC)"),
    ]
    created: list[str] = []
    for table, idx_name, cols_sql in indexes:
        if not _table_exists(cur, db_name, table):
            continue
        cur.execute(
            "SELECT COUNT(*) AS cnt FROM INFORMATION_SCHEMA.STATISTICS "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND INDEX_NAME = %s",
            (db_name, table, idx_name),
        )
        if int((cur.fetchone() or {}).get("cnt", 0)) == 0:
            is_unique = "UNIQUE " if idx_name.startswith("uq_") else ""
            cur.execute(f"CREATE {is_unique}INDEX `{idx_name}` ON `{db_name}`.`{table}` {cols_sql}")
            created.append(f"{table}.{idx_name}")
    return created


def inspect_database(db: DatabaseManager) -> dict[str, Any]:
    """Inspect existing tables, row counts, foreign keys, and indexes without altering data."""
    conn = db.open_raw_connection(include_database=False)
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME = %s",
            (db.db_name,),
        )
        exists = cur.fetchone() is not None
        if not exists:
            return {
                "database": db.db_name,
                "exists": False,
                "tables": [],
                "missing_required_tables": list(REQUIRED_TABLES),
                "missing_supplemental_tables": list(SUPPLEMENTAL_TABLES),
                "applied_migrations": [],
            }

        cur.execute(
            "SELECT TABLE_NAME, TABLE_ROWS, ENGINE "
            "FROM INFORMATION_SCHEMA.TABLES "
            "WHERE TABLE_SCHEMA = %s ORDER BY TABLE_NAME",
            (db.db_name,),
        )
        raw_tables = cur.fetchall()
        existing_names = {row["TABLE_NAME"] for row in raw_tables}

        tables_info: list[dict[str, Any]] = []
        for row in raw_tables:
            tname = row["TABLE_NAME"]
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM INFORMATION_SCHEMA.COLUMNS "
                "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s",
                (db.db_name, tname),
            )
            col_count = int((cur.fetchone() or {}).get("cnt", 0))
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE "
                "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND REFERENCED_TABLE_NAME IS NOT NULL",
                (db.db_name, tname),
            )
            fk_count = int((cur.fetchone() or {}).get("cnt", 0))
            cur.execute(
                "SELECT COUNT(DISTINCT INDEX_NAME) AS cnt FROM INFORMATION_SCHEMA.STATISTICS "
                "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s",
                (db.db_name, tname),
            )
            idx_count = int((cur.fetchone() or {}).get("cnt", 0))
            tables_info.append(
                {
                    "table": tname,
                    "engine": row["ENGINE"],
                    "estimated_rows": row["TABLE_ROWS"],
                    "columns": col_count,
                    "foreign_keys": fk_count,
                    "indexes": idx_count,
                }
            )

        applied: list[dict[str, Any]] = []
        if "schema_migrations" in existing_names:
            cur.execute(
                f"SELECT version, name, checksum, applied_at "
                f"FROM `{db.db_name}`.`schema_migrations` ORDER BY version"
            )
            applied = list(cur.fetchall())

        return {
            "database": db.db_name,
            "exists": True,
            "tables": tables_info,
            "missing_required_tables": [t for t in REQUIRED_TABLES if t not in existing_names],
            "missing_supplemental_tables": [t for t in SUPPLEMENTAL_TABLES if t not in existing_names],
            "applied_migrations": applied,
        }
    finally:
        cur.close()
        conn.close()


def discover_migrations(migrations_dir: Path) -> list[tuple[str, str, Path]]:
    """Return sorted (version, name, path) tuples for *.sql migration scripts."""
    items: list[tuple[str, str, Path]] = []
    for path in sorted(migrations_dir.glob("*.sql")):
        stem = path.stem
        parts = stem.split("_", 1)
        version = parts[0]
        name = parts[1] if len(parts) > 1 else stem
        items.append((version, name, path))
    return items


def run_migrations(
    db: DatabaseManager,
    migrations_dir: Path,
    include_data_seeds: bool = False,
) -> dict[str, Any]:
    """Idempotently apply schema + config migrations while preserving all existing records.

    By default, data-seeding migrations (e.g., 005_coimbatore_locations) are skipped
    so zero fabricated or demonstration records are inserted automatically.
    """
    ensure_database_exists(db)
    conn = db.open_raw_connection(include_database=True)
    cur = conn.cursor(dictionary=True)
    applied_now: list[str] = []
    skipped: list[str] = []
    try:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version VARCHAR(64) NOT NULL,
                name VARCHAR(255) NOT NULL,
                checksum CHAR(64) NOT NULL,
                applied_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (version)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """
        )
        conn.commit()

        # Reconcile legacy tables FIRST so supplemental FK types and config inserts always succeed.
        added_columns = ensure_additive_columns(cur, db.db_name)
        created_supp = ensure_supplemental_tables(cur, db.db_name)
        conn.commit()

        cur.execute("SELECT version, checksum FROM schema_migrations")
        existing = {row["version"]: row["checksum"] for row in cur.fetchall()}

        for version, name, path in discover_migrations(migrations_dir):
            if not include_data_seeds and version in DATA_SEED_MIGRATIONS:
                skipped.append(f"{version}_{name} (data seed skipped)")
                continue
            sql_text = path.read_text(encoding="utf-8")
            checksum = sha256_text(sql_text)
            if version in existing:
                if existing[version] != checksum:
                    logger.warning(
                        "Migration %s checksum differs from recorded value; skipping to avoid mutating history.",
                        version,
                    )
                skipped.append(f"{version}_{name}")
                continue

            statements = split_sql_statements(sql_text)
            for stmt in statements:
                cur.execute(stmt)
            cur.execute(
                "INSERT INTO schema_migrations (version, name, checksum) VALUES (%s, %s, %s)",
                (version, name, checksum),
            )
            conn.commit()
            applied_now.append(f"{version}_{name}")
            logger.info("Applied migration %s_%s (%d statements)", version, name, len(statements))

        added_indexes = ensure_additive_indexes(cur, db.db_name)
        if added_indexes:
            conn.commit()

        return {
            "database": db.db_name,
            "applied": applied_now,
            "skipped": skipped,
            "created_supplemental_tables": created_supp,
            "added_columns": added_columns,
            "added_indexes": added_indexes,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()
