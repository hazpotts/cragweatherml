"""
Feature engineering from raw hourly weather data.

For each (crag, date) pair, computes derived features from the 48 hours
of hourly weather data preceding and including the ascent date.
"""

import logging
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


def compute_features(hourly_data: dict, target_date: str) -> dict | None:
    """Compute weather features for a specific date from hourly data.

    Args:
        hourly_data: The 'hourly' dict from an Open-Meteo response, containing
                     'time' and variable arrays.
        target_date: The ascent date in YYYY-MM-DD format.

    Returns:
        Dict of computed feature values, or None if insufficient data.
    """
    times = hourly_data.get("time", [])
    if not times:
        return None

    # Parse times and build index
    try:
        parsed_times = [datetime.strptime(t, "%Y-%m-%dT%H:%M") for t in times]
    except (ValueError, TypeError):
        try:
            parsed_times = [datetime.fromisoformat(t) for t in times]
        except (ValueError, TypeError):
            logger.warning("Could not parse time formats in hourly data")
            return None

    target_dt = datetime.strptime(target_date, "%Y-%m-%d")
    target_midday = target_dt.replace(hour=12)

    # Find indices within time windows relative to target midday
    def hours_before(dt):
        """How many hours before target midday is this datetime?"""
        diff = target_midday - dt
        return diff.total_seconds() / 3600

    # Build arrays for quick access
    def get_var(name):
        return hourly_data.get(name, [])

    temp = get_var("temperature_2m")
    humidity = get_var("relative_humidity_2m")
    precip = get_var("precipitation")
    rain = get_var("rain")
    wind_speed = get_var("wind_speed_10m")
    wind_dir = get_var("wind_direction_10m")
    wind_gust = get_var("wind_gusts_10m")
    solar = get_var("shortwave_radiation")

    # Find midday index (closest to target midday)
    midday_idx = None
    min_diff = float("inf")
    for i, t in enumerate(parsed_times):
        diff = abs((t - target_midday).total_seconds())
        if diff < min_diff:
            min_diff = diff
            midday_idx = i

    if midday_idx is None:
        return None

    # Helper: get value at index safely
    def safe_get(arr, idx, default=None):
        if not arr or idx < 0 or idx >= len(arr):
            return default
        val = arr[idx]
        return val if val is not None else default

    # Helper: sum values in a time window (hours before midday)
    def sum_window(arr, hours):
        total = 0.0
        count = 0
        for i, t in enumerate(parsed_times):
            h = hours_before(t)
            if 0 <= h <= hours and i < len(arr) and arr[i] is not None:
                total += arr[i]
                count += 1
        return total if count > 0 else None

    # Helper: average values in a window
    def avg_window(arr, hours):
        total = 0.0
        count = 0
        for i, t in enumerate(parsed_times):
            h = hours_before(t)
            if 0 <= h <= hours and i < len(arr) and arr[i] is not None:
                total += arr[i]
                count += 1
        return total / count if count > 0 else None

    # Helper: max value in a window
    def max_window(arr, hours):
        max_val = None
        for i, t in enumerate(parsed_times):
            h = hours_before(t)
            if 0 <= h <= hours and i < len(arr) and arr[i] is not None:
                if max_val is None or arr[i] > max_val:
                    max_val = arr[i]
        return max_val

    # Helper: count hours meeting a condition
    def count_hours(arr, hours, condition):
        count = 0
        for i, t in enumerate(parsed_times):
            h = hours_before(t)
            if 0 <= h <= hours and i < len(arr) and arr[i] is not None:
                if condition(arr[i]):
                    count += 1
        return count

    # Hours since last rain (looking backwards from midday)
    hours_since_rain = None
    for i in range(midday_idx, -1, -1):
        if i < len(precip) and precip[i] is not None and precip[i] > 0.1:
            hours_since_rain = hours_before(parsed_times[i])
            break
    # If no rain found in the data window, set to the window size
    if hours_since_rain is None:
        hours_since_rain = hours_before(parsed_times[0]) if parsed_times else None

    features = {
        "precip_6h": sum_window(precip, 6),
        "precip_12h": sum_window(precip, 12),
        "precip_24h": sum_window(precip, 24),
        "precip_48h": sum_window(precip, 48),
        "max_precip_intensity_24h": max_window(precip, 24),
        "hours_since_last_rain": hours_since_rain,
        "temp_at_date": safe_get(temp, midday_idx),
        "avg_temp_24h": avg_window(temp, 24),
        "humidity_at_date": safe_get(humidity, midday_idx),
        "avg_humidity_24h": avg_window(humidity, 24),
        "wind_speed_at_date": safe_get(wind_speed, midday_idx),
        "max_wind_gust_24h": max_window(wind_gust, 24),
        "wind_direction_at_date": safe_get(wind_dir, midday_idx),
        "solar_radiation_24h": sum_window(solar, 24),
        "frost_hours_24h": count_hours(temp, 24, lambda x: x < 0),
    }

    return features
