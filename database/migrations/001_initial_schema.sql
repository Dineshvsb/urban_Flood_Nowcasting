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
