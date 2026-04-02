"""
HTTP fetching with rate limiting, caching to disk, and resumability.

Every fetched page is saved as raw HTML so we never re-request it.
Progress is tracked so the scraper can stop and restart cleanly.
"""

import logging
import os
import random
import time
from pathlib import Path

import requests

from config import (
    BACKOFF_STEPS,
    RAW_HTML_DIR,
    REQUEST_DELAY_MAX,
    REQUEST_DELAY_MIN,
    USER_AGENT,
)

logger = logging.getLogger(__name__)

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": USER_AGENT})


def _polite_delay():
    """Sleep for a random interval between REQUEST_DELAY_MIN and REQUEST_DELAY_MAX."""
    delay = REQUEST_DELAY_MIN + random.uniform(0, REQUEST_DELAY_MAX - REQUEST_DELAY_MIN)
    logger.debug("Sleeping %.1fs", delay)
    time.sleep(delay)


def _cache_path(crag_id: int, page_type: str) -> Path:
    """Return the cache file path for a given crag and page type.

    page_type is one of: 'meta', 'ascents-0', 'ascents-1', etc.
    """
    crag_dir = Path(RAW_HTML_DIR) / str(crag_id)
    crag_dir.mkdir(parents=True, exist_ok=True)
    return crag_dir / f"{page_type}.html"


def _is_cached(crag_id: int, page_type: str) -> bool:
    """Check if we already have a cached copy of this page."""
    path = _cache_path(crag_id, page_type)
    return path.exists() and path.stat().st_size > 0


def _read_cache(crag_id: int, page_type: str) -> str | None:
    """Read cached HTML from disk, or None if not cached."""
    path = _cache_path(crag_id, page_type)
    if path.exists() and path.stat().st_size > 0:
        return path.read_text(encoding="utf-8")
    return None


def _write_cache(crag_id: int, page_type: str, html: str):
    """Write HTML to the cache."""
    path = _cache_path(crag_id, page_type)
    path.write_text(html, encoding="utf-8")
    logger.debug("Cached %s", path)


def _fetch_with_backoff(method: str, url: str, **kwargs) -> requests.Response | None:
    """Fetch a URL with exponential backoff on errors.

    Returns the Response on success, or None if all retries failed.
    """
    for i, backoff in enumerate(BACKOFF_STEPS):
        try:
            if method == "GET":
                resp = SESSION.get(url, timeout=30, **kwargs)
            else:
                resp = SESSION.post(url, timeout=30, **kwargs)

            # Check for Retry-After header
            if resp.status_code == 429 or resp.status_code == 503:
                retry_after = resp.headers.get("Retry-After")
                wait = int(retry_after) if retry_after else backoff
                logger.warning("Rate limited (%d), waiting %ds", resp.status_code, wait)
                time.sleep(wait)
                continue

            if resp.status_code != 200:
                logger.warning(
                    "HTTP %d for %s (attempt %d/%d), backing off %ds",
                    resp.status_code, url, i + 1, len(BACKOFF_STEPS), backoff,
                )
                time.sleep(backoff)
                continue

            return resp

        except requests.RequestException as e:
            logger.warning(
                "Request error for %s (attempt %d/%d): %s, backing off %ds",
                url, i + 1, len(BACKOFF_STEPS), e, backoff,
            )
            time.sleep(backoff)
            continue

    logger.error("All retries exhausted for %s", url)
    return None


def fetch_crag_page(crag_id: int) -> str | None:
    """Fetch the main crag page (metadata, description, etc).

    Uses cache if available. Returns HTML string or None on failure.
    """
    cached = _read_cache(crag_id, "meta")
    if cached is not None:
        logger.info("Using cached meta page for crag %d", crag_id)
        return cached

    _polite_delay()

    url = f"https://www.ukclimbing.com/logbook/crag.php?id={crag_id}"
    logger.info("Fetching crag page: %s", url)

    resp = _fetch_with_backoff("GET", url, allow_redirects=True)
    if resp is None:
        return None

    html = resp.text
    _write_cache(crag_id, "meta", html)
    return html


def fetch_ascents_page(crag_id: int, auth_token: str, months: int = 120,
                       chunk_index: int = 0) -> str | None:
    """Fetch ascent data for a crag via the AJAX endpoint.

    UKC loads ascents via POST to /logbook/crag_ascents.php with parameters:
      - id: crag ID
      - auth: auth token (found on the crag page)
      - months: number of months of history

    We use chunk_index to label the cache file. For a single full fetch,
    chunk_index=0. If we later need pagination, we can use higher indices.

    Uses cache if available. Returns HTML string or None on failure.
    """
    page_type = f"ascents-{chunk_index}"
    cached = _read_cache(crag_id, page_type)
    if cached is not None:
        logger.info("Using cached ascents page for crag %d (chunk %d)", crag_id, chunk_index)
        return cached

    _polite_delay()

    url = "https://www.ukclimbing.com/logbook/crag_ascents.php"
    data = {
        "id": crag_id,
        "auth": auth_token,
        "months": months,
        "all_routes": 1,
    }
    logger.info("Fetching ascents for crag %d (months=%d, chunk=%d)", crag_id, months, chunk_index)

    resp = _fetch_with_backoff("POST", url, data=data)
    if resp is None:
        return None

    html = resp.text
    _write_cache(crag_id, page_type, html)
    return html
