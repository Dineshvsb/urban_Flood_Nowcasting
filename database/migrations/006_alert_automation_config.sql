-- Migration 006: Configurable abnormal drainage flow thresholds for Phase 8 alert automation
-- Non-destructive: INSERT IGNORE preserves administrator overrides.

INSERT IGNORE INTO system_config (config_key, config_value, value_type, description) VALUES
    ('drainage_abnormal_flow_low_pct', '5.0', 'float', 'Low flow utilization % during heavy rain (>=20 mm/h) flagged as abnormal flow'),
    ('drainage_abnormal_flow_high_pct', '110.0', 'float', 'High flow utilization % exceeding design capacity flagged as abnormal surge');
