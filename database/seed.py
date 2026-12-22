"""Optional idempotent sample-data seeder (never overwrites or deletes existing rows)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from database.connection import DatabaseManager

SAMPLE_LOCATIONS = [
    ("CBE-GDP", "Gandhipuram, Coimbatore", "Central Coimbatore", 11.0183000, 76.9725000, 411.00, 0.860, 1450.00, 25.00, 50.00, 62000),
    ("CBE-RSP", "RS Puram, Coimbatore", "West Coimbatore", 11.0089000, 76.9498000, 416.00, 0.780, 1300.00, 25.00, 50.00, 48000),
    ("CBE-PLM", "Peelamedu, Coimbatore", "East Coimbatore", 11.0297000, 77.0028000, 398.00, 0.820, 1500.00, 25.00, 55.00, 55000),
    ("CBE-THL", "Town Hall, Coimbatore", "Old Coimbatore", 10.9936000, 76.9628000, 405.00, 0.890, 1200.00, 20.00, 45.00, 58000),
]


def seed_reference_data(db: DatabaseManager, include_telemetry: bool = False) -> dict[str, int]:
    """Insert baseline sample locations (and optional telemetry) only if absent."""
    inserted_locations = 0
    inserted_rainfall = 0
    inserted_drainage = 0
    inserted_weather = 0
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)

    with db.transaction(dictionary=True) as cur:
        for loc in SAMPLE_LOCATIONS:
            cur.execute(
                """
                INSERT IGNORE INTO locations (
                    code, name, district, latitude, longitude, elevation_m,
                    impervious_ratio, drainage_capacity_lps, warning_water_level_cm,
                    critical_water_level_cm, population_exposed
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                loc,
            )
            inserted_locations += cur.rowcount

        if include_telemetry:
            cur.execute("SELECT id, code, drainage_capacity_lps FROM locations WHERE is_active = 1 ORDER BY id")
            locations = cur.fetchall()
            for idx, loc in enumerate(locations):
                cur.execute(
                    "SELECT COUNT(*) AS cnt FROM rainfall_data WHERE location_id = %s",
                    (loc["id"],),
                )
                if int((cur.fetchone() or {}).get("cnt", 0)) > 0:
                    continue
                for step in range(6):
                    ts = now - timedelta(hours=5 - step)
                    rain = round(8.0 + idx * 6.5 + step * 3.2, 2)
                    water = round(14.0 + idx * 6.0 + step * 3.8, 2)
                    cap = float(loc["drainage_capacity_lps"])
                    flow = round(cap * min(0.95, 0.30 + idx * 0.14 + step * 0.06), 2)
                    util = round((flow / cap) * 100.0, 2)
                    cur.execute(
                        """
                        INSERT INTO rainfall_data (
                            location_id, rainfall_mm_hr, rainfall_1h_mm, rainfall_3h_mm,
                            rainfall_24h_mm, duration_min, source, recorded_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, 'simulated', %s)
                        """,
                        (loc["id"], rain, rain, round(rain * 2.4, 2), round(rain * 4.8, 2), 60, ts),
                    )
                    inserted_rainfall += cur.rowcount
                    cur.execute(
                        """
                        INSERT INTO drainage_data (
                            location_id, water_level_cm, flow_rate_lps, capacity_utilization_pct,
                            blockage_pct, pump_status, sensor_status, recorded_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, 'online', %s)
                        """,
                        (
                            loc["id"],
                            water,
                            flow,
                            util,
                            round(5.0 + idx * 8.0, 2),
                            "active" if util >= 75 else "auto",
                            ts,
                        ),
                    )
                    inserted_drainage += cur.rowcount
                cur.execute(
                    """
                    INSERT INTO weather_observations (
                        location_id, temperature_c, humidity_pct, pressure_hpa,
                        wind_speed_kmh, wind_direction_deg, cloud_cover_pct,
                        condition_text, source, observed_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'simulated', %s)
                    """,
                    (
                        loc["id"],
                        round(26.5 - idx * 0.4, 2),
                        round(82.0 + idx * 3.0, 2),
                        round(1004.5 - idx * 1.1, 2),
                        round(16.0 + idx * 2.5, 2),
                        220,
                        88.0,
                        "Heavy overcast with rain bands",
                        now,
                    ),
                )
                inserted_weather += cur.rowcount

    return {
        "locations_inserted": inserted_locations,
        "rainfall_inserted": inserted_rainfall,
        "drainage_inserted": inserted_drainage,
        "weather_inserted": inserted_weather,
    }
