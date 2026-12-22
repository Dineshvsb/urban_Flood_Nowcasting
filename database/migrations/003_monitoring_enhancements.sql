-- Migration 003: Configurable drainage condition thresholds for Phase 5 monitoring
-- Additive columns (remarks, blockage_status) are applied idempotently via database/migrate.py
-- so MySQL 8.0 never errors on pre-existing columns.

INSERT IGNORE INTO system_config (config_key, config_value, value_type, description) VALUES
    ('drainage_warning_utilization_pct', '65.0', 'float', 'Drainage capacity utilization % classified as warning'),
    ('drainage_warning_blockage_pct', '30.0', 'float', 'Drainage blockage % classified as warning'),
    ('drainage_blocked_pct', '70.0', 'float', 'Drainage blockage % classified as blocked');
