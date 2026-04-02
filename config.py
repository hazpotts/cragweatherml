"""
Configuration for the UKC Crag Conditions project.

Crag list, rate limits, run windows, and other settings.
"""

# --- Scraper Settings ---

USER_AGENT = (
    "UKCragConditions/0.1 "
    "(personal ML research project; contact: hazpotts@gmail.com)"
)

# Rate limiting: wait between 20-30 seconds between requests
REQUEST_DELAY_MIN = 20  # seconds
REQUEST_DELAY_MAX = 30  # seconds

# Run window (24-hour clock, UTC). Set to None to disable.
RUN_WINDOW_START_HOUR = 1   # 1am
RUN_WINDOW_END_HOUR = 6     # 6am

# Exponential backoff on errors (seconds)
BACKOFF_STEPS = [30, 60, 120]

# How many months of ascent history to request per chunk.
# UKC supports up to ~120 months per request. We use 120 for full history.
ASCENT_MONTHS_PER_REQUEST = 120

# Maximum number of chunks to request per crag (120 months each).
# 3 chunks = 30 years, which should cover all UKC history.
ASCENT_MAX_CHUNKS = 3

# --- Weather Settings ---

# Open-Meteo rate limit: seconds between requests
WEATHER_REQUEST_DELAY = 1.0

# Days per weather API request (batch size)
WEATHER_BATCH_DAYS = 30

# --- Paths ---

DATA_DIR = "data"
RAW_HTML_DIR = "data/raw_html/crags"
DB_PATH = "data/ukc_conditions.db"

# --- Target Crags ---
# Each entry: (crag_id, name_hint)
# The name_hint is just for readability — the scraper uses the ID.
# To add more crags, just append to this list.

TARGET_CRAGS = [
    # Gritstone — Eastern Edges
    (104, "Stanage Popular"),
    (101, "Stanage Plantation"),
    (99,  "Stanage North"),
    (89,  "Burbage South"),
    (88,  "Burbage North"),
    (22,  "Froggatt Edge"),
    (21,  "Curbar Edge"),
    (20,  "Baslow Edge"),
    (95,  "Gardom's Edge"),
    (94,  "Birchen Edge"),
    (86,  "Rivelin"),
    (87,  "Bamford Edge"),
    (92,  "Higgar Tor"),
    (19,  "Millstone Edge"),
    (91,  "Lawrencefield"),
    (148, "Horseshoe Quarry"),
    (11,  "Cratcliffe Tor"),
    (96,  "Chatsworth Edge"),
    (97,  "Black Rocks"),

    # Gritstone — Western / Chew Valley / Staffordshire
    (131, "Wimberry Rocks"),
    (108, "Dovestones Edge"),
    (120, "Dovestones Quarry"),
    (105, "Roaches Lower Tier"),
    (797, "Roaches Upper Tier"),
    (899, "Hen Cloud"),
    (106, "Ramshaw Rocks"),
    (109, "Windgather Rocks"),
    (123, "Shining Clough"),
    (151, "Hobson Moor Quarry"),
    (121, "Tintwistle Knarr"),
    (137, "Castle Naze"),
    (85,  "Wharncliffe Crags"),

    # Gritstone — Kinder
    (134, "Kinder Downfall"),
    (133, "Kinder Northern Edges"),
    (136, "Dovestone Tor"),
    (900, "Newstones and Baldstones"),
    (893, "Carl Wark"),

    # Limestone — Peak District
    (138, "Stoney Middleton"),
    (140, "Water-cum-Jolly"),
    (143, "Wildcat Crags"),
    (116, "Ravensdale"),
    (119, "High Tor"),
    (127, "Willersley Castle Rocks"),
    (146, "Raven Tor Millers Dale"),
    (124, "Staden Quarry"),
    (956, "Harpur Hill Quarry"),

    # Other Peak
    (110, "Yarncliffe"),
    (111, "Harborough Rocks"),
    (112, "Brassington Rainster Rocks"),
    (93,  "Agden Rocher"),
    (135, "Standing Stones"),

    # Yorkshire
    (373,  "Almscliff"),
    (1069, "Ilkley Rocky Valley"),
    (2396, "Cow and Calf"),
    (1246, "Simon's Seat"),
    # To find more crag IDs, visit the crag page on UKC and note the number
    # at the end of the URL, e.g. /logbook/crags/almscliff-373/
    # These crags still need their IDs looked up on UKC:
    # "Caley", "Brimham", "Earl Crag", "Crookrise",
    # "Chee Dale", "Ravenstones"
]
