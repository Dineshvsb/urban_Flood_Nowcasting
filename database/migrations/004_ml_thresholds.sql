-- Migration 004: Configurable ML flood prediction prototype thresholds
-- Non-destructive: uses INSERT IGNORE to preserve administrator overrides.

INSERT IGNORE INTO system_config (config_key, config_value, value_type, description) VALUES
    ('ml_low_max_pct', '34', 'int', 'Upper probability % bound (inclusive) for Low risk (prototype default 0-34)'),
    ('ml_medium_max_pct', '69', 'int', 'Upper probability % bound (inclusive) for Medium risk (prototype default 35-69; 70-100 High)'),
    ('ml_model_mode', 'auto', 'string', 'Prediction engine mode: auto (load trained artifact else prototype) or prototype');
