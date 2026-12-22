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
