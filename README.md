# UKC Crag Conditions ML

A personal, non-commercial research project that scrapes historical climbing ascent data from [UKClimbing.com](https://www.ukclimbing.com/) (UKC), cross-references it with historical weather data from [Open-Meteo](https://open-meteo.com/), and will ultimately train a machine learning model to predict climbing conditions at UK crags.

## Project Phases

1. **Scraper** — Collect historical ascent logs from UKC crag pages
2. **Weather Enrichment** — Pair each ascent date/crag with historical weather data from Open-Meteo
3. **ML Model** — Train a conditions prediction model (future work)

## Setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Phase 1: Scraping UKC

The scraper collects crag metadata and historical ascent logs from UKC's logbook pages.

### How it works

- Fetches each crag's main page to extract metadata (rock type, altitude, aspect, lat/lon, description)
- Fetches ascent logs via the same AJAX endpoint UKC's frontend uses (`/logbook/crag_ascents.php`)
- Ascent history is requested in chunks (up to 120 months per request) to get full history
- All raw HTML is cached to disk so pages are never re-fetched
- Progress is tracked in an SQLite database for resumability

### Rate limiting and ethics

This scraper is designed to be extremely polite to UKC's servers:

- **One request every 20-30 seconds** (randomised delay)
- Descriptive User-Agent header with contact email
- Configurable run window (default: 1am-6am) to avoid peak hours
- Exponential backoff on errors (30s, 60s, 120s, then skip)
- Respects `Retry-After` headers
- All fetched pages are cached — no page is ever requested twice

### Running the scraper

```bash
# Fetch a single crag to inspect the HTML structure
python3 -m scraper.run_scraper --inspect --crag-id 22

# Run the full scraper (respects run window by default)
python3 -m scraper.run_scraper

# Run ignoring the time window (for testing)
python3 -m scraper.run_scraper --ignore-window

# Set custom run window
python3 -m scraper.run_scraper --start-hour 2 --end-hour 5
```

### What is NOT scraped

- User profile pages
- Forum posts
- Authenticated/logged-in content
- Images
- Route descriptions or guidebook content (licensed from Rockfax)

## Phase 2: Weather Enrichment

Enriches each ascent record with historical weather data from the Open-Meteo Archive API.

### How it works

- For each unique (crag, date) pair, fetches 48 hours of hourly weather data
- Requests are batched by crag, fetching 30-day chunks to minimise API calls
- Computes derived features: precipitation windows, hours since rain, temperature, humidity, wind, solar radiation, frost hours
- Rate-limited to ~1 request per second

### Running the enrichment

```bash
# Enrich all ascent records with weather data
python3 -m weather.run_enrichment

# Enrich a specific crag only
python3 -m weather.run_enrichment --crag-id 22
```

## Data Storage

All data is stored in a local SQLite database at `data/ukc_conditions.db`.

### Tables

- `crags` — Crag metadata (name, rock type, altitude, aspect, lat/lon, etc.)
- `ascents` — Individual ascent records (date, route, climber, style)
- `weather_features` — Computed weather features per (crag, date) pair

## Project Structure

```
├── README.md
├── requirements.txt
├── config.py              # Crag list, rate limits, run windows
├── scraper/
│   ├── __init__.py
│   ├── fetcher.py         # HTTP fetching with rate limiting, caching, resumability
│   ├── parser.py          # HTML parsing for crag metadata and ascent logs
│   └── run_scraper.py     # Main entry point for scraping
├── weather/
│   ├── __init__.py
│   ├── open_meteo.py      # Open-Meteo API client
│   ├── features.py        # Feature engineering from raw weather data
│   └── run_enrichment.py  # Main entry point for weather enrichment
└── data/
    ├── raw_html/          # Cached HTML pages (gitignored)
    └── ukc_conditions.db  # SQLite database (gitignored)
```

## Ethical Considerations

- This project only accesses publicly available data on UKC
- The scraper is deliberately slow and polite to avoid impacting the site
- No authenticated content is accessed
- No guidebook content (licensed from Rockfax) is scraped
- Data is used purely for personal, non-commercial ML research
- Contact email is included in the User-Agent for transparency
