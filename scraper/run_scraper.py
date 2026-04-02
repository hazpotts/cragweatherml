"""
Main entry point for the UKC scraper.

Usage:
    # Inspect a single crag (fetch + show parsed structure)
    python -m scraper.run_scraper --inspect --crag-id 22

    # Run the full scraper
    python -m scraper.run_scraper

    # Run ignoring the time window
    python -m scraper.run_scraper --ignore-window
"""

import argparse
import logging
import sys
from datetime import datetime

from config import (
    ASCENT_MAX_CHUNKS,
    ASCENT_MONTHS_PER_REQUEST,
    RUN_WINDOW_END_HOUR,
    RUN_WINDOW_START_HOUR,
    TARGET_CRAGS,
)
from scraper.db import (
    get_connection,
    get_progress,
    init_db,
    insert_ascents,
    update_progress,
    upsert_crag,
)
from scraper.fetcher import fetch_ascents_page, fetch_crag_page
from scraper.parser import parse_ascents, parse_crag_metadata

logger = logging.getLogger(__name__)


def check_run_window(start_hour: int, end_hour: int) -> bool:
    """Check if the current time is within the allowed run window."""
    now = datetime.now()
    if start_hour <= end_hour:
        return start_hour <= now.hour < end_hour
    else:
        # Window spans midnight, e.g. 23-6
        return now.hour >= start_hour or now.hour < end_hour


def inspect_crag(crag_id: int):
    """Fetch a single crag and display the parsed structure for verification."""
    print(f"\n{'='*60}")
    print(f"INSPECTING CRAG ID: {crag_id}")
    print(f"{'='*60}\n")

    # Fetch and parse metadata
    html = fetch_crag_page(crag_id)
    if html is None:
        print("ERROR: Could not fetch crag page")
        return

    meta = parse_crag_metadata(crag_id, html)
    print("CRAG METADATA:")
    print(f"  Name:        {meta.name}")
    print(f"  Slug:        {meta.slug}")
    print(f"  URL:         {meta.url}")
    print(f"  Rock type:   {meta.rock_type}")
    print(f"  Altitude:    {meta.altitude_m}m")
    print(f"  Aspect:      {meta.aspect}")
    print(f"  Latitude:    {meta.latitude}")
    print(f"  Longitude:   {meta.longitude}")
    print(f"  Auth token:  {meta.auth_token}")
    print(f"  Description: {(meta.conditions_notes or '')[:200]}...")

    if not meta.auth_token:
        print("\nERROR: No auth token found — cannot fetch ascents")
        return

    # Fetch and parse ascents (just 2 months for inspection)
    print(f"\n{'='*60}")
    print("FETCHING ASCENTS (2 months)...")
    ascent_html = fetch_ascents_page(crag_id, meta.auth_token, months=2)
    if ascent_html is None:
        print("ERROR: Could not fetch ascents page")
        return

    ascents = parse_ascents(crag_id, ascent_html)
    print(f"\nParsed {len(ascents)} ascents. First 10:")
    print(f"{'Date':<12} {'Route':<30} {'Style':<15} {'Climber':<20}")
    print("-" * 77)
    for a in ascents[:10]:
        print(f"{a.date or '?':<12} {(a.route_name or '?'):<30} {(a.style or '?'):<15} {(a.climber_username or '?'):<20}")

    if len(ascents) > 10:
        print(f"  ... and {len(ascents) - 10} more")


def scrape_crag(conn, crag_id: int, name_hint: str):
    """Scrape a single crag: metadata + ascent history."""
    progress = get_progress(conn, crag_id)

    # Step 1: Fetch and parse metadata
    if not progress["meta_scraped"]:
        logger.info("Scraping metadata for crag %d (%s)", crag_id, name_hint)
        html = fetch_crag_page(crag_id)
        if html is None:
            logger.error("Failed to fetch crag page for %d, skipping", crag_id)
            return

        meta = parse_crag_metadata(crag_id, html)
        if not meta.name:
            logger.error("Could not parse crag name for %d, skipping", crag_id)
            return

        upsert_crag(conn, meta)
        update_progress(conn, crag_id, meta_scraped=True)
        logger.info("Saved metadata for %s (id=%d)", meta.name, crag_id)
    else:
        logger.info("Metadata already scraped for crag %d (%s)", crag_id, name_hint)
        # We still need the auth token for ascents
        html = fetch_crag_page(crag_id)  # Will use cache
        if html is None:
            return
        meta = parse_crag_metadata(crag_id, html)

    # Step 2: Fetch and parse ascents
    if not progress["ascents_scraped"]:
        if not meta.auth_token:
            logger.error("No auth token for crag %d, cannot fetch ascents", crag_id)
            return

        all_ascents = []
        for chunk in range(ASCENT_MAX_CHUNKS):
            # Calculate month offset: chunk 0 = most recent 120 months,
            # chunk 1 = 120-240 months ago, etc.
            # UKC's months parameter counts backwards from now.
            months = ASCENT_MONTHS_PER_REQUEST * (chunk + 1)

            logger.info("Fetching ascents chunk %d (months=%d) for crag %d", chunk, months, crag_id)
            ascent_html = fetch_ascents_page(
                crag_id, meta.auth_token, months=months, chunk_index=chunk,
            )
            if ascent_html is None:
                logger.warning("Failed to fetch ascents chunk %d for crag %d", chunk, crag_id)
                break

            ascents = parse_ascents(crag_id, ascent_html)
            if not ascents:
                logger.info("No more ascents for crag %d at chunk %d", crag_id, chunk)
                break

            new_count = len(ascents) - len(all_ascents)
            all_ascents = ascents  # Each larger months value includes all previous
            logger.info("Got %d total ascents (chunk %d)", len(all_ascents), chunk)

            # If this chunk didn't add many new ascents, we've likely reached the end
            if new_count < 10:
                break

        if all_ascents:
            insert_ascents(conn, all_ascents)
            update_progress(conn, crag_id, ascents_scraped=True, ascent_count=len(all_ascents))
            logger.info("Saved %d ascents for crag %d (%s)", len(all_ascents), crag_id, name_hint)
        else:
            update_progress(conn, crag_id, ascents_scraped=True, ascent_count=0)
            logger.info("No ascents found for crag %d (%s)", crag_id, name_hint)
    else:
        logger.info(
            "Ascents already scraped for crag %d (%s) — %d records",
            crag_id, name_hint, progress["ascent_count"],
        )


def main():
    parser = argparse.ArgumentParser(description="UKC Crag Scraper")
    parser.add_argument("--inspect", action="store_true",
                        help="Inspect a single crag (fetch + show parsed data)")
    parser.add_argument("--crag-id", type=int,
                        help="Specific crag ID to scrape or inspect")
    parser.add_argument("--ignore-window", action="store_true",
                        help="Ignore the run-time window restriction")
    parser.add_argument("--start-hour", type=int, default=RUN_WINDOW_START_HOUR,
                        help="Run window start hour (24h)")
    parser.add_argument("--end-hour", type=int, default=RUN_WINDOW_END_HOUR,
                        help="Run window end hour (24h)")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="Enable debug logging")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if args.inspect:
        crag_id = args.crag_id or 22  # Default to Froggatt Edge
        inspect_crag(crag_id)
        return

    # Check run window
    if not args.ignore_window:
        if not check_run_window(args.start_hour, args.end_hour):
            logger.info(
                "Outside run window (%02d:00-%02d:00). Use --ignore-window to override.",
                args.start_hour, args.end_hour,
            )
            sys.exit(0)

    # Determine which crags to scrape
    if args.crag_id:
        crags = [(args.crag_id, f"crag-{args.crag_id}")]
    else:
        crags = TARGET_CRAGS

    # Initialize database
    conn = get_connection()
    init_db(conn)

    logger.info("Starting scrape of %d crags", len(crags))

    for i, (crag_id, name_hint) in enumerate(crags):
        # Re-check run window periodically
        if not args.ignore_window and i > 0 and i % 5 == 0:
            if not check_run_window(args.start_hour, args.end_hour):
                logger.info("Run window ended. Stopping. Progress is saved.")
                break

        logger.info("--- Crag %d/%d: %s (id=%d) ---", i + 1, len(crags), name_hint, crag_id)
        try:
            scrape_crag(conn, crag_id, name_hint)
        except Exception:
            logger.exception("Error scraping crag %d (%s), skipping", crag_id, name_hint)
            continue

    conn.close()
    logger.info("Scraping complete.")


if __name__ == "__main__":
    main()
