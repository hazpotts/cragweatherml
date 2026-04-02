"""
SQLite database setup and operations for storing scraped data.
"""

import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from config import DB_PATH
from scraper.parser import Ascent, CragMetadata

logger = logging.getLogger(__name__)


def get_connection() -> sqlite3.Connection:
    """Get a connection to the SQLite database, creating it if needed."""
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(conn: sqlite3.Connection):
    """Create tables if they don't exist."""
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS crags (
            crag_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            slug TEXT,
            rock_type TEXT,
            altitude_m INTEGER,
            aspect TEXT,
            latitude REAL,
            longitude REAL,
            conditions_notes TEXT,
            url TEXT,
            scraped_at TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS ascents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            crag_id INTEGER NOT NULL,
            date DATE,
            route_name TEXT,
            climber_username TEXT,
            style TEXT,
            comment TEXT,
            scraped_at TIMESTAMP,
            FOREIGN KEY (crag_id) REFERENCES crags(crag_id)
        );

        CREATE INDEX IF NOT EXISTS idx_ascents_crag_date ON ascents(crag_id, date);

        CREATE TABLE IF NOT EXISTS weather_features (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            crag_id INTEGER NOT NULL,
            date DATE NOT NULL,
            precip_6h REAL,
            precip_12h REAL,
            precip_24h REAL,
            precip_48h REAL,
            max_precip_intensity_24h REAL,
            hours_since_last_rain REAL,
            temp_at_date REAL,
            avg_temp_24h REAL,
            humidity_at_date REAL,
            avg_humidity_24h REAL,
            wind_speed_at_date REAL,
            max_wind_gust_24h REAL,
            wind_direction_at_date REAL,
            solar_radiation_24h REAL,
            frost_hours_24h REAL,
            UNIQUE(crag_id, date),
            FOREIGN KEY (crag_id) REFERENCES crags(crag_id)
        );

        CREATE TABLE IF NOT EXISTS scrape_progress (
            crag_id INTEGER PRIMARY KEY,
            meta_scraped INTEGER DEFAULT 0,
            ascents_scraped INTEGER DEFAULT 0,
            ascent_count INTEGER DEFAULT 0,
            last_updated TIMESTAMP
        );
    """)
    conn.commit()


def upsert_crag(conn: sqlite3.Connection, meta: CragMetadata):
    """Insert or update crag metadata."""
    now = datetime.now(timezone.utc).isoformat()
    conn.execute("""
        INSERT INTO crags (crag_id, name, slug, rock_type, altitude_m, aspect,
                          latitude, longitude, conditions_notes, url, scraped_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(crag_id) DO UPDATE SET
            name=excluded.name,
            slug=excluded.slug,
            rock_type=excluded.rock_type,
            altitude_m=excluded.altitude_m,
            aspect=excluded.aspect,
            latitude=excluded.latitude,
            longitude=excluded.longitude,
            conditions_notes=excluded.conditions_notes,
            url=excluded.url,
            scraped_at=excluded.scraped_at
    """, (
        meta.crag_id, meta.name, meta.slug, meta.rock_type,
        meta.altitude_m, meta.aspect, meta.latitude, meta.longitude,
        meta.conditions_notes, meta.url, now,
    ))
    conn.commit()


def insert_ascents(conn: sqlite3.Connection, ascents: list[Ascent]):
    """Insert ascent records. Clears existing ascents for the crag first
    to avoid duplicates on re-runs."""
    if not ascents:
        return

    crag_id = ascents[0].crag_id
    now = datetime.now(timezone.utc).isoformat()

    # Delete existing ascents for this crag to allow clean re-import
    conn.execute("DELETE FROM ascents WHERE crag_id = ?", (crag_id,))

    conn.executemany("""
        INSERT INTO ascents (crag_id, date, route_name, climber_username, style, comment, scraped_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, [
        (a.crag_id, a.date, a.route_name, a.climber_username, a.style, a.comment, now)
        for a in ascents
    ])
    conn.commit()
    logger.info("Inserted %d ascents for crag %d", len(ascents), crag_id)


def update_progress(conn: sqlite3.Connection, crag_id: int,
                    meta_scraped: bool | None = None,
                    ascents_scraped: bool | None = None,
                    ascent_count: int | None = None):
    """Update scrape progress for a crag."""
    now = datetime.now(timezone.utc).isoformat()

    # Ensure row exists
    conn.execute("""
        INSERT OR IGNORE INTO scrape_progress (crag_id) VALUES (?)
    """, (crag_id,))

    if meta_scraped is not None:
        conn.execute(
            "UPDATE scrape_progress SET meta_scraped=?, last_updated=? WHERE crag_id=?",
            (int(meta_scraped), now, crag_id),
        )
    if ascents_scraped is not None:
        conn.execute(
            "UPDATE scrape_progress SET ascents_scraped=?, last_updated=? WHERE crag_id=?",
            (int(ascents_scraped), now, crag_id),
        )
    if ascent_count is not None:
        conn.execute(
            "UPDATE scrape_progress SET ascent_count=?, last_updated=? WHERE crag_id=?",
            (ascent_count, now, crag_id),
        )
    conn.commit()


def get_progress(conn: sqlite3.Connection, crag_id: int) -> dict:
    """Get scrape progress for a crag."""
    row = conn.execute(
        "SELECT meta_scraped, ascents_scraped, ascent_count FROM scrape_progress WHERE crag_id=?",
        (crag_id,),
    ).fetchone()
    if row is None:
        return {"meta_scraped": False, "ascents_scraped": False, "ascent_count": 0}
    return {
        "meta_scraped": bool(row[0]),
        "ascents_scraped": bool(row[1]),
        "ascent_count": row[2] or 0,
    }


def get_unique_crag_dates(conn: sqlite3.Connection, crag_id: int | None = None) -> list[tuple[int, str, float, float]]:
    """Get unique (crag_id, date) pairs that need weather data.

    Returns list of (crag_id, date, latitude, longitude) tuples
    for dates that don't yet have weather features.
    """
    query = """
        SELECT DISTINCT a.crag_id, a.date, c.latitude, c.longitude
        FROM ascents a
        JOIN crags c ON a.crag_id = c.crag_id
        LEFT JOIN weather_features w ON a.crag_id = w.crag_id AND a.date = w.date
        WHERE a.date IS NOT NULL
          AND c.latitude IS NOT NULL
          AND c.longitude IS NOT NULL
          AND w.id IS NULL
    """
    params = []
    if crag_id is not None:
        query += " AND a.crag_id = ?"
        params.append(crag_id)

    query += " ORDER BY a.crag_id, a.date"

    return conn.execute(query, params).fetchall()
