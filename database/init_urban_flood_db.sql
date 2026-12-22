-- Combined Non-Destructive SQL Initialization Script for urban_flood_db (MySQL 8.0)
-- Safe to run on an empty or existing database: uses CREATE ... IF NOT EXISTS and INSERT IGNORE.
CREATE DATABASE IF NOT EXISTS urban_flood_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE urban_flood_db;
-- ===== 001_initial_schema.sql =====
-- Migration 001: Initial Urban Flood Nowcasting System schema (MySQL 8.0)
-- Non-destructive: uses CREATE TABLE IF NOT EXISTS to preserve existing tables and records.

CREATE TABLE IF NOT EXISTS schema_migrations (
    version VARCHAR(64) NOT NULL,
    name VARCHAR(255) NOT NULL,
    checksum CHAR(64) NOT NULL,
    applied_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (version)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS users (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    username VARCHAR(64) NOT NULL,
    email VARCHAR(255) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    full_name VARCHAR(120) NOT NULL,
    role ENUM('admin', 'operator', 'viewer') NOT NULL DEFAULT 'viewer',
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    last_login_at DATETIME NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_users_username (username),
    UNIQUE KEY uq_users_email (email),
    KEY idx_users_role_active (role, is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS locations (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    code VARCHAR(32) NOT NULL,
    name VARCHAR(120) NOT NULL,
    district VARCHAR(120) NULL,
    latitude DECIMAL(10, 7) NOT NULL,
    longitude DECIMAL(10, 7) NOT NULL,
    elevation_m DECIMAL(7, 2) NOT NULL DEFAULT 0.00,
    impervious_ratio DECIMAL(4, 3) NOT NULL DEFAULT 0.650,
    drainage_capacity_lps DECIMAL(12, 2) NOT NULL DEFAULT 1000.00,
    warning_water_level_cm DECIMAL(7, 2) NOT NULL DEFAULT 30.00,
    critical_water_level_cm DECIMAL(7, 2) NOT NULL DEFAULT 60.00,
    population_exposed INT UNSIGNED NOT NULL DEFAULT 0,
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_locations_code (code),
    KEY idx_locations_active (is_active),
    KEY idx_locations_district (district),
    KEY idx_locations_coords (latitude, longitude),
    CONSTRAINT chk_locations_lat CHECK (latitude BETWEEN -90 AND 90),
    CONSTRAINT chk_locations_lon CHECK (longitude BETWEEN -180 AND 180),
    CONSTRAINT chk_locations_impervious CHECK (impervious_ratio BETWEEN 0 AND 1),
    CONSTRAINT chk_locations_capacity CHECK (drainage_capacity_lps > 0),
    CONSTRAINT chk_locations_water_thresholds CHECK (critical_water_level_cm >= warning_water_level_cm AND warning_water_level_cm >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS rainfall_data (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    location_id BIGINT UNSIGNED NOT NULL,
    rainfall_mm_hr DECIMAL(8, 2) NOT NULL,
    rainfall_1h_mm DECIMAL(8, 2) NOT NULL DEFAULT 0.00,
    rainfall_3h_mm DECIMAL(8, 2) NOT NULL DEFAULT 0.00,
    rainfall_24h_mm DECIMAL(8, 2) NOT NULL DEFAULT 0.00,
    duration_min INT UNSIGNED NOT NULL DEFAULT 60,
    source ENUM('sensor', 'radar', 'api', 'manual', 'simulated') NOT NULL DEFAULT 'sensor',
    recorded_at DATETIME NOT NULL,
    created_by BIGINT UNSIGNED NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_rainfall_loc_time (location_id, recorded_at DESC),
    KEY idx_rainfall_recorded_at (recorded_at DESC),
    KEY idx_rainfall_source (source),
    CONSTRAINT fk_rainfall_location FOREIGN KEY (location_id) REFERENCES locations (id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_rainfall_created_by FOREIGN KEY (created_by) REFERENCES users (id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT chk_rainfall_nonneg CHECK (
        rainfall_mm_hr >= 0 AND rainfall_1h_mm >= 0 AND rainfall_3h_mm >= 0 AND rainfall_24h_mm >= 0
    )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS drainage_data (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    location_id BIGINT UNSIGNED NOT NULL,
    water_level_cm DECIMAL(8, 2) NOT NULL,
    flow_rate_lps DECIMAL(12, 2) NOT NULL,
    capacity_utilization_pct DECIMAL(6, 2) NOT NULL,
    blockage_pct DECIMAL(5, 2) NOT NULL DEFAULT 0.00,
    pump_status ENUM('off', 'auto', 'active', 'fault', 'maintenance') NOT NULL DEFAULT 'auto',
    sensor_status ENUM('online', 'degraded', 'offline', 'maintenance') NOT NULL DEFAULT 'online',
    recorded_at DATETIME NOT NULL,
    created_by BIGINT UNSIGNED NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_drainage_loc_time (location_id, recorded_at DESC),
    KEY idx_drainage_recorded_at (recorded_at DESC),
    KEY idx_drainage_status (sensor_status, pump_status),
    CONSTRAINT fk_drainage_location FOREIGN KEY (location_id) REFERENCES locations (id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_drainage_created_by FOREIGN KEY (created_by) REFERENCES users (id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT chk_drainage_nonneg CHECK (
        water_level_cm >= 0 AND flow_rate_lps >= 0 AND capacity_utilization_pct >= 0
    ),
    CONSTRAINT chk_drainage_blockage CHECK (blockage_pct BETWEEN 0 AND 100)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS weather_observations (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    location_id BIGINT UNSIGNED NOT NULL,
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
    CONSTRAINT fk_weather_location FOREIGN KEY (location_id) REFERENCES locations (id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT chk_weather_humidity CHECK (humidity_pct IS NULL OR (humidity_pct BETWEEN 0 AND 100)),
    CONSTRAINT chk_weather_cloud CHECK (cloud_cover_pct IS NULL OR (cloud_cover_pct BETWEEN 0 AND 100)),
    CONSTRAINT chk_weather_wind_dir CHECK (wind_direction_deg IS NULL OR (wind_direction_deg BETWEEN 0 AND 360))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS flood_predictions (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    location_id BIGINT UNSIGNED NOT NULL,
    rainfall_data_id BIGINT UNSIGNED NULL,
    drainage_data_id BIGINT UNSIGNED NULL,
    horizon_minutes SMALLINT UNSIGNED NOT NULL DEFAULT 60,
    runoff_index DECIMAL(8, 4) NOT NULL DEFAULT 0.0000,
    coupling_score DECIMAL(6, 4) NOT NULL DEFAULT 0.0000,
    predicted_water_depth_cm DECIMAL(8, 2) NOT NULL DEFAULT 0.00,
    overflow_probability DECIMAL(5, 4) NOT NULL DEFAULT 0.0000,
    risk_level ENUM('low', 'moderate', 'high', 'critical') NOT NULL,
    model_version VARCHAR(64) NOT NULL DEFAULT 'coupling-baseline-v1',
    confidence_score DECIMAL(5, 4) NULL,
    features_json JSON NULL,
    predicted_for DATETIME NOT NULL,
    created_by BIGINT UNSIGNED NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_pred_loc_created (location_id, created_at DESC),
    KEY idx_pred_risk_time (risk_level, predicted_for DESC),
    KEY idx_pred_model_version (model_version),
    CONSTRAINT fk_pred_location FOREIGN KEY (location_id) REFERENCES locations (id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_pred_rainfall FOREIGN KEY (rainfall_data_id) REFERENCES rainfall_data (id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT fk_pred_drainage FOREIGN KEY (drainage_data_id) REFERENCES drainage_data (id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT fk_pred_created_by FOREIGN KEY (created_by) REFERENCES users (id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT chk_pred_horizon CHECK (horizon_minutes > 0),
    CONSTRAINT chk_pred_coupling CHECK (coupling_score BETWEEN 0 AND 1),
    CONSTRAINT chk_pred_prob CHECK (overflow_probability BETWEEN 0 AND 1),
    CONSTRAINT chk_pred_confidence CHECK (confidence_score IS NULL OR (confidence_score BETWEEN 0 AND 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS flood_alerts (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    location_id BIGINT UNSIGNED NOT NULL,
    prediction_id BIGINT UNSIGNED NULL,
    severity ENUM('advisory', 'watch', 'warning', 'emergency') NOT NULL,
    title VARCHAR(160) NOT NULL,
    message TEXT NOT NULL,
    status ENUM('active', 'acknowledged', 'resolved', 'dismissed') NOT NULL DEFAULT 'active',
    triggered_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    acknowledged_by BIGINT UNSIGNED NULL,
    acknowledged_at DATETIME NULL,
    resolved_by BIGINT UNSIGNED NULL,
    resolved_at DATETIME NULL,
    resolution_note TEXT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_alerts_status_severity (status, severity, triggered_at DESC),
    KEY idx_alerts_loc_status (location_id, status),
    CONSTRAINT fk_alerts_location FOREIGN KEY (location_id) REFERENCES locations (id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_alerts_prediction FOREIGN KEY (prediction_id) REFERENCES flood_predictions (id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT fk_alerts_ack_by FOREIGN KEY (acknowledged_by) REFERENCES users (id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT fk_alerts_res_by FOREIGN KEY (resolved_by) REFERENCES users (id)
        ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS alert_notifications (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    alert_id BIGINT UNSIGNED NOT NULL,
    recipient_user_id BIGINT UNSIGNED NULL,
    channel ENUM('dashboard', 'email', 'sms', 'webhook') NOT NULL DEFAULT 'dashboard',
    target VARCHAR(255) NULL,
    delivery_status ENUM('pending', 'sent', 'failed', 'read') NOT NULL DEFAULT 'pending',
    error_message VARCHAR(500) NULL,
    sent_at DATETIME NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_notif_alert (alert_id),
    KEY idx_notif_status (delivery_status, created_at DESC),
    CONSTRAINT fk_notif_alert FOREIGN KEY (alert_id) REFERENCES flood_alerts (id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_notif_user FOREIGN KEY (recipient_user_id) REFERENCES users (id)
        ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS flood_history (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    location_id BIGINT UNSIGNED NOT NULL,
    event_date DATE NOT NULL,
    peak_rainfall_mm_hr DECIMAL(8, 2) NOT NULL DEFAULT 0.00,
    total_rainfall_mm DECIMAL(8, 2) NOT NULL DEFAULT 0.00,
    peak_water_depth_cm DECIMAL(8, 2) NOT NULL DEFAULT 0.00,
    duration_minutes INT UNSIGNED NOT NULL DEFAULT 0,
    severity ENUM('minor', 'moderate', 'severe', 'catastrophic') NOT NULL,
    affected_area_sqkm DECIMAL(8, 3) NULL,
    casualties INT UNSIGNED NOT NULL DEFAULT 0,
    damage_estimate_usd DECIMAL(14, 2) NULL,
    notes TEXT NULL,
    source VARCHAR(100) NULL,
    created_by BIGINT UNSIGNED NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_history_loc_date (location_id, event_date DESC),
    KEY idx_history_severity (severity),
    CONSTRAINT fk_history_location FOREIGN KEY (location_id) REFERENCES locations (id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_history_created_by FOREIGN KEY (created_by) REFERENCES users (id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT chk_history_nonneg CHECK (
        peak_rainfall_mm_hr >= 0 AND total_rainfall_mm >= 0 AND peak_water_depth_cm >= 0
    )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS admin_logs (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NULL,
    action VARCHAR(100) NOT NULL,
    entity_type VARCHAR(64) NOT NULL,
    entity_id VARCHAR(64) NULL,
    details_json JSON NULL,
    ip_address VARCHAR(45) NULL,
    user_agent VARCHAR(255) NULL,
    status ENUM('success', 'failure') NOT NULL DEFAULT 'success',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_admin_logs_user_time (user_id, created_at DESC),
    KEY idx_admin_logs_action_time (action, created_at DESC),
    KEY idx_admin_logs_entity (entity_type, entity_id),
    CONSTRAINT fk_admin_logs_user FOREIGN KEY (user_id) REFERENCES users (id)
        ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS system_config (
    config_key VARCHAR(100) NOT NULL,
    config_value TEXT NOT NULL,
    value_type ENUM('string', 'int', 'float', 'bool', 'json') NOT NULL DEFAULT 'string',
    description VARCHAR(255) NULL,
    updated_by BIGINT UNSIGNED NULL,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (config_key),
    CONSTRAINT fk_system_config_updated_by FOREIGN KEY (updated_by) REFERENCES users (id)
        ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;


-- ===== 002_default_config.sql =====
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


-- ===== 003_monitoring_enhancements.sql =====
-- Migration 003: Configurable drainage condition thresholds for Phase 5 monitoring
-- Additive columns (remarks, blockage_status) are applied idempotently via database/migrate.py
-- so MySQL 8.0 never errors on pre-existing columns.

INSERT IGNORE INTO system_config (config_key, config_value, value_type, description) VALUES
    ('drainage_warning_utilization_pct', '65.0', 'float', 'Drainage capacity utilization % classified as warning'),
    ('drainage_warning_blockage_pct', '30.0', 'float', 'Drainage blockage % classified as warning'),
    ('drainage_blocked_pct', '70.0', 'float', 'Drainage blockage % classified as blocked');


-- ===== 004_ml_thresholds.sql =====
-- Migration 004: Configurable ML flood prediction prototype thresholds
-- Non-destructive: uses INSERT IGNORE to preserve administrator overrides.

INSERT IGNORE INTO system_config (config_key, config_value, value_type, description) VALUES
    ('ml_low_max_pct', '34', 'int', 'Upper probability % bound (inclusive) for Low risk (prototype default 0-34)'),
    ('ml_medium_max_pct', '69', 'int', 'Upper probability % bound (inclusive) for Medium risk (prototype default 35-69; 70-100 High)'),
    ('ml_model_mode', 'auto', 'string', 'Prediction engine mode: auto (load trained artifact else prototype) or prototype');


-- ===== 005_coimbatore_locations.sql =====
-- Migration 005: Insert the 4 Coimbatore monitoring locations if absent.
-- Non-destructive: INSERT IGNORE preserves any existing database records and coordinates.

INSERT IGNORE INTO locations (
    code, name, district, latitude, longitude, elevation_m,
    impervious_ratio, drainage_capacity_lps, warning_water_level_cm,
    critical_water_level_cm, population_exposed, is_active
) VALUES
    ('CBE-GDP', 'Gandhipuram, Coimbatore', 'Central Coimbatore', 11.0183000, 76.9725000, 411.00, 0.860, 1450.00, 25.00, 50.00, 62000, 1),
    ('CBE-RSP', 'RS Puram, Coimbatore', 'West Coimbatore', 11.0089000, 76.9498000, 416.00, 0.780, 1300.00, 25.00, 50.00, 48000, 1),
    ('CBE-PLM', 'Peelamedu, Coimbatore', 'East Coimbatore', 11.0297000, 77.0028000, 398.00, 0.820, 1500.00, 25.00, 55.00, 55000, 1),
    ('CBE-THL', 'Town Hall, Coimbatore', 'Old Coimbatore', 10.9936000, 76.9628000, 405.00, 0.890, 1200.00, 20.00, 45.00, 58000, 1);


-- ===== 006_alert_automation_config.sql =====
-- Migration 006: Configurable abnormal drainage flow thresholds for Phase 8 alert automation
-- Non-destructive: INSERT IGNORE preserves administrator overrides.

INSERT IGNORE INTO system_config (config_key, config_value, value_type, description) VALUES
    ('drainage_abnormal_flow_low_pct', '5.0', 'float', 'Low flow utilization % during heavy rain (>=20 mm/h) flagged as abnormal flow'),
    ('drainage_abnormal_flow_high_pct', '110.0', 'float', 'High flow utilization % exceeding design capacity flagged as abnormal surge');

