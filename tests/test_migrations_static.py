"""Static validation of MySQL 8.0 migration scripts."""

from __future__ import annotations

from pathlib import Path

from database.migrate import REQUIRED_TABLES, SUPPLEMENTAL_TABLES, discover_migrations, split_sql_statements

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "database" / "migrations"


def test_migrations_exist_and_have_no_destructive_sql():
    migrations = discover_migrations(MIGRATIONS_DIR)
    assert len(migrations) >= 2
    for _, _, path in migrations:
        text = path.read_text(encoding="utf-8")
        lower = text.lower()
        for forbidden in ("drop database", "drop table", "truncate table", "delete from"):
            assert forbidden not in lower, f"Forbidden SQL '{forbidden}' in {path.name}"
        stmts = split_sql_statements(text)
        assert len(stmts) >= 1


def test_initial_schema_defines_all_required_tables_pks_fks_and_indexes():
    sql = (MIGRATIONS_DIR / "001_initial_schema.sql").read_text(encoding="utf-8").lower()
    for table in REQUIRED_TABLES + SUPPLEMENTAL_TABLES:
        assert f"create table if not exists {table}" in sql, f"Missing table: {table}"
    assert sql.count("primary key") >= len(REQUIRED_TABLES) + len(SUPPLEMENTAL_TABLES)
    assert sql.count("foreign key") >= 10
    assert sql.count("key idx_") >= 15
    assert "check (" in sql
    assert "utf8mb4_unicode_ci" in sql
