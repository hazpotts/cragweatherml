"""
Open-Meteo Historical Weather API client.

Fetches hourly weather data for crag locations. Batches requests by date range
to minimize API calls.

API docs: https://open-meteo.com/en/docs/historical-weather-api
"""

import logging
import time

import requests

from config import USER_AGENT, WEATHER_REQUEST_DELAY

logger = logging.getLogger(__name__)

BASE_URL = "https://archive-api.open-meteo.com/v1/archive"

HOURLY_VARIABLES = [
    "temperature_2m",
    "relative_humidity_2m",
    "precipitation",
    "rain",
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_gusts_10m",
    "shortwave_radiation",
    "soil_moisture_0_to_7cm",
]

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": USER_AGENT})


def fetch_weather(latitude: float, longitude: float,
                  start_date: str, end_date: str) -> dict | None:
    """Fetch hourly weather data from Open-Meteo for a date range.

    Args:
        latitude: Crag latitude
        longitude: Crag longitude
        start_date: Start date in YYYY-MM-DD format
        end_date: End date in YYYY-MM-DD format

    Returns:
        Dict with 'hourly' key containing time series data, or None on failure.
    """
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "start_date": start_date,
        "end_date": end_date,
        "hourly": ",".join(HOURLY_VARIABLES),
        "timezone": "Europe/London",
    }

    logger.debug(
        "Fetching weather for (%.4f, %.4f) from %s to %s",
        latitude, longitude, start_date, end_date,
    )

    time.sleep(WEATHER_REQUEST_DELAY)

    try:
        resp = SESSION.get(BASE_URL, params=params, timeout=30)
        if resp.status_code != 200:
            logger.warning(
                "Open-Meteo returned %d for (%.4f, %.4f) %s to %s: %s",
                resp.status_code, latitude, longitude, start_date, end_date,
                resp.text[:200],
            )
            return None

        data = resp.json()
        if "hourly" not in data:
            logger.warning("No hourly data in response for %s to %s", start_date, end_date)
            return None

        return data

    except requests.RequestException as e:
        logger.warning("Request error fetching weather: %s", e)
        return None
    except ValueError as e:
        logger.warning("JSON decode error: %s", e)
        return None
