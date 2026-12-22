# Database Setup Guide (`urban_flood_db`)

## Safety Guarantee

All migrations in `database/migrations/` and helpers in `database/migrate.py` are strictly **non-destructive**:
- `CREATE DATABASE IF NOT EXISTS`
- `CREATE TABLE IF NOT EXISTS`
- `INSERT IGNORE` (preserves existing rows, coordinates, and admin overrides)
- Idempotent `INFORMATION_SCHEMA` checks before adding new columns or performance indexes
- Zero `DROP`, `TRUNCATE`, or bulk `DELETE` statements

## Core & Supplemental Tables (12 Total)

**Required tables (8):** `users`, `locations`, `rainfall_data`, `drainage_data`, `flood_predictions`, `flood_alerts`, `flood_history`, `admin_logs`

**Supplemental tables (4):** `weather_observations`, `alert_notifications`, `system_config`, `schema_migrations`

Engine: `InnoDB` · Charset: `utf8mb4` · Collation: `utf8mb4_0900_ai_ci`

## Migrations Sequence

1. `001_initial_schema.sql` — 12 tables with PKs, FKs, MySQL 8.0 `CHECK` constraints, and core time-series indexes.
2. `002_default_config.sql` — Baseline coupling weights, alert thresholds, cooldown window, and model identifier.
3. `003_monitoring_enhancements.sql` — Drainage warning/critical/blocked thresholds (`65%`, `30%`, `70%`).
4. `004_ml_thresholds.sql` — Configurable ML probability bands (`ml_low_max_pct=34`, `ml_medium_max_pct=69`, `ml_model_mode=auto`).
5. `005_coimbatore_locations.sql` — Inserts Gandhipuram, RS Puram, Peelamedu, and Town Hall (Coimbatore) via `INSERT IGNORE` without altering existing coordinates.
6. `006_alert_automation_config.sql` — Abnormal drainage flow thresholds (`5%` low during heavy rain, `110%` surge).

**Additive columns ensured automatically by `database/migrate.py`:**
- `rainfall_data.remarks`
- `drainage_data.blockage_status`, `drainage_data.remarks`
- `flood_alerts.rainfall_data_id`, `drainage_data_id`, `alert_type`, `trigger_reason`
- `alert_notifications.is_read`, `read_at`

**Performance indexes ensured automatically:**
- `flood_alerts.idx_alerts_type_status (location_id, alert_type, status)`
- `alert_notifications.idx_notif_channel_read (channel, is_read, created_at DESC)`
- `drainage_data.idx_drainage_blockage (blockage_status, recorded_at DESC)`

## Commands

```powershell
# Read-only inspection
python scripts/verify_backend.py --inspect

# Apply pending migrations + additive columns + performance indexes
python scripts/verify_backend.py --migrate

# Optional: seed Coimbatore stations + 6 hours of clearly tagged source='simulated' telemetry
python scripts/verify_backend.py --seed --telemetry

# Create initial administrator securely
flask --app app.py create-admin --username admin --email admin@example.org --full-name "System Admin"
```
