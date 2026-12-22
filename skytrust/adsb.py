"""
adsb.lol client: fetch the aircraft over Dubai and convert them to our report
columns. Shared by scripts/collect_adsb.py (CSV collector) and the live API
feed (skytrust/live.py), so both read the API the same way.

Why this source: OpenSky only sees 1-7 aircraft over Dubai. adsb.lol is a
community ADS-B network (open data, ODbL licence) with its own receivers.
API facts (checked Dec 2026, https://www.adsb.lol/docs/open-data/api/):
  - endpoint  /v2/lat/<lat>/lon/<lon>/dist/<radius_nm>   (radius up to 250 nm)
  - limit     500 requests/day per IP without a key (HTTP 429 when exceeded).
              A free key raises this; send it as the "x-api-key" header.
(airplanes.live was the first choice, but its API now returns 403
 "Missing or invalid API key" for anonymous requests.)

The API searches a circle, but our area is a box, so we ask for a circle that
covers the whole box and then drop aircraft outside it.
"""

import requests

# Same Dubai bounding box as the OpenSky collector (degrees)
LAT_MIN, LAT_MAX = 24.7, 25.5
LON_MIN, LON_MAX = 54.8, 55.8

# Centre of the box, and a radius big enough to cover its corners.
# Half-diagonal: 0.4 deg lat = 24 nm, 0.5 deg lon at 25N = 27 nm -> ~36 nm.
CENTER_LAT = (LAT_MIN + LAT_MAX) / 2
CENTER_LON = (LON_MIN + LON_MAX) / 2
RADIUS_NM = 40

API_URL = f"https://api.adsb.lol/v2/lat/{CENTER_LAT}/lon/{CENTER_LON}/dist/{RADIUS_NM}"
SOURCE = "adsb.lol"
# Identify ourselves honestly instead of the default "python-requests"
HEADERS = {"User-Agent": "SkyTrust/0.1 (student research project)"}

# Unit conversions (the API uses aviation units; OpenSky uses SI)
FT_TO_M = 0.3048
KT_TO_MS = 0.514444
FPM_TO_MS = FT_TO_M / 60

# Same columns as collect_opensky.py, plus extras at the end.
# Columns the API cannot fill (origin_country, sensors) are left empty.
CSV_COLUMNS = [
    "poll_time",        # unix time when we received the response
    "api_time",         # unix time the API says the snapshot is for
    "icao24",           # unique 24-bit transponder address (hex)
    "callsign",
    "origin_country",   # not provided by this API (empty)
    "time_position",    # unix time of the last position update
    "last_contact",     # unix time of the last message of any kind
    "longitude",
    "latitude",
    "baro_altitude",    # metres
    "on_ground",
    "velocity",         # ground speed, m/s
    "true_track",       # heading, degrees clockwise from north
    "vertical_rate",    # m/s
    "sensors",          # not provided by this API (empty)
    "geo_altitude",     # metres
    "squawk",
    "spi",
    "position_source",  # e.g. adsb_icao, mlat, tisb_icao (text, not OpenSky's 0-3 code)
    # --- extras not in the OpenSky collector ---
    "source",           # which feed this row came from
    "registration",     # e.g. A6-EUA
    "aircraft_type",    # ICAO type code, e.g. A388
]


def convert(value, factor):
    """Multiply a number by a unit factor; pass None (missing) through unchanged."""
    if isinstance(value, (int, float)):
        return round(value * factor, 2)
    return None


def fetch_aircraft():
    """Ask adsb.lol for all aircraft in the circle around Dubai.

    Returns (api_time_seconds, list_of_aircraft_dicts).
    """
    resp = requests.get(API_URL, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    body = resp.json()
    api_time = body.get("now", 0) / 1000  # API gives milliseconds
    return api_time, body.get("ac") or []


def in_box(ac):
    """True if the aircraft has a position inside our Dubai box."""
    lat, lon = ac.get("lat"), ac.get("lon")
    if lat is None or lon is None:
        return False
    return LAT_MIN <= lat <= LAT_MAX and LON_MIN <= lon <= LON_MAX


def aircraft_to_row(poll_time, api_time, ac):
    """Turn one adsb.lol aircraft dict into a dict matching CSV_COLUMNS."""
    alt_baro = ac.get("alt_baro")  # feet, or the string "ground"
    on_ground = alt_baro == "ground"

    # "seen" / "seen_pos" = seconds since last message / last position
    seen = ac.get("seen")
    seen_pos = ac.get("seen_pos")

    return {
        "poll_time": poll_time,
        "api_time": round(api_time, 1),
        "icao24": ac.get("hex", "").lower(),
        "callsign": (ac.get("flight") or "").strip(),
        "origin_country": None,
        "time_position": round(api_time - seen_pos, 1) if seen_pos is not None else None,
        "last_contact": round(api_time - seen, 1) if seen is not None else None,
        "longitude": ac.get("lon"),
        "latitude": ac.get("lat"),
        "baro_altitude": 0.0 if on_ground else convert(alt_baro, FT_TO_M),
        "on_ground": on_ground,
        "velocity": convert(ac.get("gs"), KT_TO_MS),
        "true_track": ac.get("track"),
        "vertical_rate": convert(ac.get("baro_rate"), FPM_TO_MS),
        "sensors": None,
        "geo_altitude": convert(ac.get("alt_geom"), FT_TO_M),
        "squawk": ac.get("squawk"),
        "spi": bool(ac.get("spi")),
        "position_source": ac.get("type"),
        "source": SOURCE,
        "registration": ac.get("r"),
        "aircraft_type": ac.get("t"),
    }
