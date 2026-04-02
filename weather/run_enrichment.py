"""
Main entry point for weather enrichment.

For each unique (crag, date) pair in the ascent database, fetches historical
weather data from Open-Meteo and computes derived features.

Usage:
    python -m weather.run_enrichment
    python -m weather.run_enrichment --crag-id 22
"""

import argparse
import logging
from collections import defaultdict
from datetime import datetime, timedelta

from config import WEATHER_BATCH_DAYS
from scraper.db import get_connection, get_unique_crag_dates, init_db
from weather.features import compute_features
from weather.open_meteo import fetch_weather

logger = logging.getLogger(__name__)


def enrich_crag(conn, crag_id: int, dates: list[str],
                latitude: float, longitude: float):
    """Fetch weather and compute features for a crag's dates.

    Batches date ranges into chunks of WEATHER_BATCH_DAYS to minimize API calls.
    """
    if not dates:
        return

    # Sort dates and group into contiguous batches
    sorted_dates = sorted(set(dates))
    logger.info(
        "Enriching crag %d: %d unique dates (%s to %s)",
        crag_id, len(sorted_dates), sorted_dates[0], sorted_dates[-1],
    )

    # We need 48 hours before each date, so extend the start by 2 days
    all_min = datetime.strptime(sorted_dates[0], "%Y-%m-%d") - timedelta(days=2)
    all_max = datetime.strptime(sorted_dates[-1], "%Y-%m-%d")

    # Fetch weather in batches
    batch_start = all_min
    all_hourly = {"time": []}
    for var in ["temperature_2m", "relative_humidity_2m", "precipitation", "rain",
                "wind_speed_10m", "wind_direction_10m", "wind_gusts_10m",
                "shortwave_radiation", "soil_moisture_0_to_7cm"]:
        all_hourly[var] = []

    while batch_start <= all_max:
        batch_end = min(batch_start + timedelta(days=WEATHER_BATCH_DAYS), all_max)

        data = fetch_weather(
            latitude, longitude,
            batch_start.strftime("%Y-%m-%d"),
            batch_end.strftime("%Y-%m-%d"),
        )

        if data and "hourly" in data:
            hourly = data["hourly"]
            all_hourly["time"].extend(hourly.get("time", []))
            for var in all_hourly:
                if var != "time":
                    all_hourly[var].extend(hourly.get(var, []))

        batch_start = batch_end + timedelta(days=1)

    if not all_hourly["time"]:
        logger.warning("No weather data retrieved for crag %d", crag_id)
        return

    # Compute features for each date
    inserted = 0
    for date_str in sorted_dates:
        features = compute_features(all_hourly, date_str)
        if features is None:
            logger.debug("Could not compute features for crag %d, date %s", crag_id, date_str)
            continue

        conn.execute("""
            INSERT OR REPLACE INTO weather_features
            (crag_id, date, precip_6h, precip_12h, precip_24h, precip_48h,
             max_precip_intensity_24h, hours_since_last_rain,
             temp_at_date, avg_temp_24h, humidity_at_date, avg_humidity_24h,
             wind_speed_at_date, max_wind_gust_24h, wind_direction_at_date,
             solar_radiation_24h, frost_hours_24h)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            crag_id, date_str,
            features["precip_6h"], features["precip_12h"],
            features["precip_24h"], features["precip_48h"],
            features["max_precip_intensity_24h"], features["hours_since_last_rain"],
            features["temp_at_date"], features["avg_temp_24h"],
            features["humidity_at_date"], features["avg_humidity_24h"],
            features["wind_speed_at_date"], features["max_wind_gust_24h"],
            features["wind_direction_at_date"],
            features["solar_radiation_24h"], features["frost_hours_24h"],
        ))
        inserted += 1

    conn.commit()
    logger.info("Inserted %d weather feature records for crag %d", inserted, crag_id)


def main():
    parser = argparse.ArgumentParser(description="Weather Enrichment")
    parser.add_argument("--crag-id", type=int, help="Enrich only a specific crag")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    conn = get_connection()
    init_db(conn)

    # Get all (crag, date) pairs needing weather data
    rows = get_unique_crag_dates(conn, crag_id=args.crag_id)
    if not rows:
        logger.info("No (crag, date) pairs need weather enrichment.")
        return

    # Group by crag
    crag_groups = defaultdict(lambda: {"dates": [], "lat": None, "lon": None})
    for crag_id, date, lat, lon in rows:
        crag_groups[crag_id]["dates"].append(date)
        crag_groups[crag_id]["lat"] = lat
        crag_groups[crag_id]["lon"] = lon

    logger.info(
        "Enriching %d crags with %d total (crag, date) pairs",
        len(crag_groups), len(rows),
    )

    for crag_id, info in crag_groups.items():
        try:
            enrich_crag(conn, crag_id, info["dates"], info["lat"], info["lon"])
        except Exception:
            logger.exception("Error enriching crag %d", crag_id)
            continue

    conn.close()
    logger.info("Weather enrichment complete.")


if __name__ == "__main__":
    main()
