-- Migration 002: Default runtime thresholds and coupling parameters
-- Non-destructive: uses INSERT IGNORE so existing administrator overrides are preserved.

INSERT IGNORE INTO system_config (config_key, config_value, value_type, description) VALUES
    ('rainfall_weight', '0.55', 'float', 'Weight of rainfall runoff pressure in baseline coupling score'),
    ('drainage_weight', '0.45', 'float', 'Weight of drainage utilization/blockage in baseline coupling score'),
    ('alert_moderate_threshold', '0.40', 'float', 'Overflow probability threshold for moderate risk'),
    ('alert_high_threshold', '0.65', 'float', 'Overflow probability threshold for high risk (triggers warning alert)'),
    ('alert_critical_threshold', '0.82', 'float', 'Overflow probability threshold for critical risk (triggers emergency alert)'),
    ('drainage_critical_utilization_pct', '85.0', 'float', 'Drainage capacity utilization percentage considered critical'),
    ('drainage_critical_blockage_pct', '50.0', 'float', 'Drainage blockage percentage considered critical'),
    ('alert_cooldown_minutes', '30', 'int', 'Window to suppress duplicate active alerts for the same location'),
    ('active_model_version', 'coupling-baseline-v1', 'string', 'Identifier of active prediction model/engine');
