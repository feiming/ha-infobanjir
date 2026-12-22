"""Constants for the Public Infobanjir integration."""
from datetime import timedelta

DOMAIN = "infobanjir"

BASE_URL = "https://publicinfobanjir.water.gov.my"
DATA_URL = f"{BASE_URL}/aras-air/data-paras-air/aras-air-data/"
PAGE_URL = f"{BASE_URL}/aras-air/data-paras-air/?state={{state}}&type=NEGERI&lang=en"
GRAPH_URL = f"{BASE_URL}/index.php/wl-graph/?stationid={{graph_id}}"
HISTORY_URL = f"{BASE_URL}/wp-content/themes/enlighten/query/getwaterlevellast7dayslead.php"
RAIN_URL = f"{BASE_URL}/wp-content/themes/shapely/agency/searchresultrainfall.php"
RAIN_PAGE_URL = f"{BASE_URL}/hujan/data-hujan/?state={{state}}&type=NEGERI&lang=en"
RAIN_GRAPH_URL = f"{BASE_URL}/index.php/rf-graph/?stationid={{graph_id}}"

CONF_STATES = "states"
CONF_BASINS = "basins"
CONF_STATIONS = "stations"
CONF_RAIN_DISTRICTS = "rain_districts"
CONF_RAIN_STATIONS = "rain_stations"
CONF_WEATHER = "weather_warnings"
CONF_SEA = "sea_warnings"

UPDATE_INTERVAL = timedelta(minutes=15)

STATES: dict[str, str] = {
    "PLS": "Perlis",
    "KDH": "Kedah",
    "PNG": "Pulau Pinang",
    "PRK": "Perak",
    "SEL": "Selangor",
    "WLH": "W.P. Kuala Lumpur",
    "PTJ": "W.P. Putrajaya",
    "NSN": "Negeri Sembilan",
    "MLK": "Melaka",
    "JHR": "Johor",
    "PHG": "Pahang",
    "TRG": "Terengganu",
    "KEL": "Kelantan",
    "SRK": "Sarawak",
    "SAB": "Sabah",
    "WLP": "W.P. Labuan",
}

STATUS_NORMAL = "normal"
STATUS_ALERT = "alert"
STATUS_WARNING = "warning"
STATUS_DANGER = "danger"
STATUS_OFFLINE = "offline"
STATUS_OPTIONS = [STATUS_NORMAL, STATUS_ALERT, STATUS_WARNING, STATUS_DANGER, STATUS_OFFLINE]
ABOVE_NORMAL = (STATUS_ALERT, STATUS_WARNING, STATUS_DANGER)

# Rain intensity in one hour, as categorised on the site (mm)
RAIN_NONE = "none"
RAIN_LIGHT = "light"  # 1-10
RAIN_MODERATE = "moderate"  # 11-30
RAIN_HEAVY = "heavy"  # 31-60
RAIN_VERY_HEAVY = "very_heavy"  # >60
RAIN_OFFLINE = "offline"
RAIN_OPTIONS = [RAIN_NONE, RAIN_LIGHT, RAIN_MODERATE, RAIN_HEAVY, RAIN_VERY_HEAVY, RAIN_OFFLINE]

# MET Malaysia weather warnings via data.gov.my
WEATHER_URL = "https://api.data.gov.my/weather/warning"
WEATHER_ATTRIBUTION = "Weather warnings: MET Malaysia via data.gov.my (CC BY 4.0)"

# How each state is written in warning text
STATE_NAMES: dict[str, tuple[str, ...]] = {
    "PLS": ("Perlis",),
    "KDH": ("Kedah",),
    "PNG": ("Pulau Pinang", "Penang"),
    "PRK": ("Perak",),
    "SEL": ("Selangor",),
    "WLH": ("Kuala Lumpur",),
    "PTJ": ("Putrajaya",),
    "NSN": ("Negeri Sembilan",),
    "MLK": ("Melaka", "Malacca"),
    "JHR": ("Johor",),
    "PHG": ("Pahang",),
    "TRG": ("Terengganu",),
    "KEL": ("Kelantan",),
    "SRK": ("Sarawak",),
    "SAB": ("Sabah",),
    "WLP": ("Labuan",),
}

WARN_LEVELS = ["warning", "alert", "severe", "danger"]  # low -> high
