"""Weather observation service with optional Open-Meteo integration and DB fallback."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import requests

from database.connection import DatabaseManager
from repositories.location_repo import LocationRepository
from repositories.weather_repo import WeatherRepository
from utils.exceptions import NotFoundError, ValidationError

logger = logging.getLogger(__name__)

WMO_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    80: "Rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
}


class WeatherService:
    def __init__(
        self,
        db: DatabaseManager,
        external_enabled: bool = False,
        request_timeout: int = 5,
        api_url: str = "https://api.open-meteo.com/v1/forecast",
    ) -> None:
        self.db = db
        self.external_enabled = external_enabled
        self.request_timeout = request_timeout
        self.api_url = api_url or "https://api.open-meteo.com/v1/forecast"
        self.weather = WeatherRepository(db)
        self.locations = LocationRepository(db)

    def list_observations(
        self,
        page: int,
        per_page: int,
        location_id: int | None = None,
        source: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        if start and end and start > end:
            raise ValidationError("start datetime must be <= end datetime.")
        return self.weather.list_observations(
            page, per_page, location_id=location_id, source=source, start=start, end=end
        )

    def get_latest_per_location(self) -> list[dict[str, Any]]:
        return self.weather.get_latest_per_location()

    def create_observation(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.locations.get_by_id(payload["location_id"]):
            raise NotFoundError(f"Location {payload['location_id']} not found.")
        with self.db.transaction() as cur:
            new_id = self.weather.create(payload, cursor=cur)
            created = self.weather.get_by_id(new_id, cursor=cur)
        return created or {"id": new_id}

    def fetch_live_or_cached(self, location_id: int, persist: bool = False) -> dict[str, Any]:
        location = self.locations.get_by_id(location_id)
        if not location:
            raise NotFoundError(f"Location {location_id} not found.")

        if self.external_enabled:
            try:
                resp = requests.get(
                    self.api_url,
                    params={
                        "latitude": float(location["latitude"]),
                        "longitude": float(location["longitude"]),
                        "current": (
                            "temperature_2m,relative_humidity_2m,surface_pressure,"
                            "cloud_cover,wind_speed_10m,wind_direction_10m,weather_code"
                        ),
                    },
                    timeout=self.request_timeout,
                )
                resp.raise_for_status()
                current = resp.json().get("current") or {}
                raw_code = current.get("weather_code")
                wmo_code = int(raw_code) if raw_code is not None else -1
                obs = {
                    "location_id": location_id,
                    "temperature_c": current.get("temperature_2m"),
                    "humidity_pct": current.get("relative_humidity_2m"),
                    "pressure_hpa": current.get("surface_pressure"),
                    "wind_speed_kmh": current.get("wind_speed_10m"),
                    "wind_direction_deg": current.get("wind_direction_10m"),
                    "cloud_cover_pct": current.get("cloud_cover"),
                    "condition_text": WMO_CODES.get(wmo_code, "Unknown"),
                    "source": "open-meteo",
                    "observed_at": datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0),
                }
                if persist:
                    with self.db.transaction() as cur:
                        new_id = self.weather.create(obs, cursor=cur)
                        saved = self.weather.get_by_id(new_id, cursor=cur)
                    return {"mode": "live_persisted", "observation": saved or obs}
                return {"mode": "live", "observation": obs}
            except (requests.RequestException, ValueError, TypeError) as exc:
                logger.warning("Open-Meteo weather fetch failed for location %s: %s", location_id, exc)

        cached = self.weather.get_latest_for_location(location_id)
        return {
            "mode": "cached_fallback" if cached else "unavailable",
            "data_origin": "live_api" if (cached and cached.get("source") in {"open-meteo", "openweather"}) else (cached.get("source") if cached else "none"),
            "external_enabled": self.external_enabled,
            "observation": cached,
        }

    def fetch_open_meteo_rainfall(self, location: dict[str, Any]) -> dict[str, Any] | None:
        """Fetch live precipitation from Open-Meteo tagged explicitly as source='api'."""
        if not self.external_enabled:
            return None
        try:
            resp = requests.get(
                self.api_url,
                params={
                    "latitude": float(location["latitude"]),
                    "longitude": float(location["longitude"]),
                    "current": "precipitation,rain",
                    "hourly": "precipitation",
                    "past_days": 1,
                    "forecast_days": 1,
                },
                timeout=self.request_timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            current = data.get("current") or {}
            hourly_vals = [float(v) for v in ((data.get("hourly") or {}).get("precipitation") or []) if v is not None]
            rate = float(current.get("precipitation") or current.get("rain") or 0.0)
            rain_3h = round(sum(hourly_vals[-3:]), 2) if hourly_vals else rate
            rain_24h = round(sum(hourly_vals[-24:]), 2) if hourly_vals else rate
            return {
                "location_id": int(location["id"]),
                "rainfall_mm_hr": round(max(0.0, rate), 2),
                "rainfall_1h_mm": round(max(0.0, rate), 2),
                "rainfall_3h_mm": max(0.0, rain_3h),
                "rainfall_24h_mm": max(0.0, rain_24h),
                "duration_min": 60,
                "source": "api",
                "remarks": "Live precipitation ingested from Open-Meteo API",
                "recorded_at": datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0),
            }
        except (requests.RequestException, ValueError, TypeError) as exc:
            logger.warning("Open-Meteo rainfall fetch failed for location %s: %s", location.get("id"), exc)
            return None
