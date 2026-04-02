"""
HTML parsing for UKC crag metadata and ascent logs.

Based on the actual HTML structure observed from UKC pages (inspected April 2026):

Crag metadata (from the main crag page):
  - Name: <meta property="og:title" content="...">
  - Lat/lon: <meta property="place:location:latitude" content="...">
  - Rock type, altitude, aspect: inside <div id="crag_thumb"> as
    <b>Rocktype</b> Gritstone<br><b>Altitude</b> 263m a.s.l<br><b>Faces</b> W
  - Auth token: in a <script> block as `auth = '...'`
  - Description: inside <div id="features_info">
  - URL slug: from <meta property="og:url" content="...">

Ascent data (from POST to /logbook/crag_ascents.php):
  - HTML table with columns: Climb name, Grade, Style, Climber, Date
  - Date format: "31 Mar" (current year) or "2 Apr, 2025" (older)
"""

import logging
import re
from dataclasses import dataclass
from datetime import datetime

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


@dataclass
class CragMetadata:
    crag_id: int
    name: str | None = None
    slug: str | None = None
    rock_type: str | None = None
    altitude_m: int | None = None
    aspect: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    conditions_notes: str | None = None
    url: str | None = None
    auth_token: str | None = None


@dataclass
class Ascent:
    crag_id: int
    date: str | None = None  # ISO format YYYY-MM-DD
    route_name: str | None = None
    climber_username: str | None = None
    style: str | None = None
    comment: str | None = None  # Not currently available in UKC ascent tables


def parse_crag_metadata(crag_id: int, html: str) -> CragMetadata:
    """Parse crag metadata from the main crag page HTML."""
    soup = BeautifulSoup(html, "html.parser")
    meta = CragMetadata(crag_id=crag_id)

    # Name from og:title
    og_title = soup.find("meta", property="og:title")
    if og_title:
        meta.name = og_title.get("content", "").strip()

    # URL and slug from og:url
    og_url = soup.find("meta", property="og:url")
    if og_url:
        meta.url = og_url.get("content", "").strip()
        # Extract slug from URL like /logbook/crags/froggatt_edge-22/
        # or /logbook/froggatt_edge-22/
        slug_match = re.search(r"/logbook/(?:crags/)?([^/]+?)(?:-\d+)?/?$", meta.url)
        if slug_match:
            meta.slug = slug_match.group(1)

    # Latitude and longitude from meta tags
    lat_tag = soup.find("meta", property="place:location:latitude")
    lon_tag = soup.find("meta", property="place:location:longitude")
    if lat_tag:
        try:
            meta.latitude = float(lat_tag.get("content", ""))
        except (ValueError, TypeError):
            pass
    if lon_tag:
        try:
            meta.longitude = float(lon_tag.get("content", ""))
        except (ValueError, TypeError):
            pass

    # Rock type, altitude, aspect from the crag_thumb div
    # Pattern: <b>Rocktype</b> Gritstone<br><b>Altitude</b> 263m a.s.l<br><b>Faces</b> W
    crag_thumb = soup.find("div", id="crag_thumb")
    if crag_thumb:
        thumb_text = crag_thumb.get_text()

        rocktype_match = re.search(r"Rocktype\s+(\S+)", thumb_text)
        if rocktype_match:
            meta.rock_type = rocktype_match.group(1).strip()

        altitude_match = re.search(r"Altitude\s+(\d+)", thumb_text)
        if altitude_match:
            meta.altitude_m = int(altitude_match.group(1))

        faces_match = re.search(r"Faces\s+(\S+)", thumb_text)
        if faces_match:
            meta.aspect = faces_match.group(1).strip()

    # Auth token from inline script: auth = '44b0e5886680'
    auth_match = re.search(r"auth\s*=\s*'([a-f0-9]+)'", html)
    if auth_match:
        meta.auth_token = auth_match.group(1)

    # Description / conditions notes from features_info div
    features_div = soup.find("div", id="features_info")
    if features_div:
        # Get text content, stripping the "Crag features" heading
        paragraphs = features_div.find_all("p")
        if paragraphs:
            meta.conditions_notes = "\n".join(p.get_text().strip() for p in paragraphs)

    return meta


def _parse_ascent_date(date_str: str) -> str | None:
    """Parse UKC date strings into ISO format (YYYY-MM-DD).

    UKC uses:
      - "31 Mar" for dates in the current year
      - "2 Apr, 2025" for older dates
    """
    date_str = date_str.strip()
    if not date_str:
        return None

    # Try "day Mon, year" format first (e.g. "2 Apr, 2025")
    for fmt in ("%d %b, %Y", "%d %b %Y"):
        try:
            dt = datetime.strptime(date_str, fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue

    # Try "day Mon" format (current year)
    try:
        dt = datetime.strptime(date_str, "%d %b")
        dt = dt.replace(year=datetime.now().year)
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        pass

    logger.warning("Could not parse date: '%s'", date_str)
    return None


def parse_ascents(crag_id: int, html: str) -> list[Ascent]:
    """Parse ascent records from the AJAX ascent response HTML.

    The HTML contains a table with rows like:
    <tr>
      <td><a href='/logbook/c.php?i=10915'>Grip</a> <em>Tody's Wall</em></td>
      <td nowrap>E2 5b *</td>
      <td nowrap>Lead O/S</td>
      <td class='d-none d-sm-table-cell'><a href='...'><b>username</b></a></td>
      <td class='text-nowrap'>31 Mar</td>
    </tr>
    """
    soup = BeautifulSoup(html, "html.parser")
    ascents = []

    table = soup.find("table", class_="table")
    if not table:
        logger.warning("No ascent table found for crag %d", crag_id)
        return ascents

    tbody = table.find("tbody")
    if not tbody:
        logger.warning("No tbody found in ascent table for crag %d", crag_id)
        return ascents

    rows = tbody.find_all("tr")
    for row in rows:
        cells = row.find_all("td")
        if len(cells) < 5:
            continue

        # Column 0: Route name (inside <a> tag)
        route_link = cells[0].find("a")
        route_name = route_link.get_text().strip() if route_link else cells[0].get_text().strip()

        # Column 1: Grade (we don't store this currently, but it's available)
        # Column 2: Style
        style = cells[2].get_text().strip()

        # Column 3: Climber username (inside <b> tag within <a>)
        # Note: Some climbers have "Hidden" privacy — shown as <i>Hidden</i>
        # with a missing </td> that causes cell merging in BS4.
        climber_b = cells[3].find("b")
        if climber_b:
            climber_username = climber_b.get_text().strip()
        else:
            climber_i = cells[3].find("i")
            if climber_i and "hidden" in climber_i.get_text().lower():
                climber_username = None  # Hidden/anonymous climber
            else:
                climber_username = cells[3].get_text().strip() or None

        # Column 4: Date
        # When a climber is "Hidden", the malformed HTML may merge columns.
        # The date cell is always the last cell with class 'text-nowrap'.
        date_cell = cells[-1]
        date_str = date_cell.get_text().strip()
        date_iso = _parse_ascent_date(date_str)

        ascents.append(Ascent(
            crag_id=crag_id,
            date=date_iso,
            route_name=route_name,
            climber_username=climber_username,
            style=style,
        ))

    logger.info("Parsed %d ascents for crag %d", len(ascents), crag_id)
    return ascents
