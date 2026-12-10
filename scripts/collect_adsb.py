"""
Collect live aircraft positions over Dubai from the adsb.lol ADS-B API.

Why this source: OpenSky only sees 1-7 aircraft over Dubai. adsb.lol is a
community ADS-B network (open data, ODbL licence) with its own receivers.
API facts (checked Dec 2026, https://www.adsb.lol/docs/open-data/api/):
  - endpoint  /v2/lat/<lat>/lon/<lon>/dist/<radius_nm>   (radius up to 250 nm)
  - limit     500 requests/day per IP without a key (HTTP 429 when exceeded).
              A free key raises this; send it as the "x-api-key" header.
  - A 20-minute run at the default 15 s interval uses 80 requests.
(airplanes.live was the first choice, but its API now returns 403
 "Missing or invalid API key" for anonymous requests.)

The API searches a circle, but our area is a box, so we ask for a circle that
covers the whole box and then drop aircraft outside it.

Output: data/adsb_<timestamp>.csv, using the same column names as
collect_opensky.py (converted to the same units: metres, m/s), plus a few extras.

Usage (from the project root, with the venv active):
    python scripts/collect_adsb.py                    # 20 min, every 15 s
    python scripts/collect_adsb.py --duration 60      # quick 1-minute test
"""

import argparse
import csv
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

# --- Settings -----------------------------------------------------------------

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

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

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


# --- Helpers ------------------------------------------------------------------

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


# --- Main loop ----------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Collect ADS-B positions over Dubai.")
    parser.add_argument("--interval", type=int, default=15,
                        help="seconds between polls (mind the 500 requests/day limit)")
    parser.add_argument("--duration", type=int, default=20 * 60, help="total run time in seconds")
    args = parser.parse_args()
    args.interval = max(args.interval, 1)  # never hammer the API

    DATA_DIR.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_path = DATA_DIR / f"adsb_{stamp}.csv"

    print(f"Source: {SOURCE} ({RADIUS_NM} nm around {CENTER_LAT:.2f}, {CENTER_LON:.2f})")
    print(f"Writing to {out_path}")
    print(f"Polling every {args.interval}s for {args.duration}s. Ctrl+C to stop early.\n")

    end_time = time.time() + args.duration
    total_rows = 0

    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()

        try:
            while time.time() < end_time:
                started = time.time()
                try:
                    api_time, aircraft = fetch_aircraft()
                    poll_time = int(time.time())
                    inside = [ac for ac in aircraft if in_box(ac)]
                    for ac in inside:
                        writer.writerow(aircraft_to_row(poll_time, api_time, ac))
                    f.flush()  # make sure rows hit disk even if we crash later
                    total_rows += len(inside)
                    clock = datetime.now().strftime("%H:%M:%S")
                    print(f"[{clock}] {len(inside):3d} aircraft in box "
                          f"({len(aircraft)} in circle)  (total rows: {total_rows})")
                except requests.RequestException as e:
                    # Network errors / rate limits (HTTP 429): log and keep going
                    print(f"Request failed: {e}")

                # Sleep the rest of the interval (accounts for request time)
                elapsed = time.time() - started
                time.sleep(max(0, min(args.interval - elapsed, end_time - time.time())))
        except KeyboardInterrupt:
            print("\nStopped by user.")

    print(f"\nDone. {total_rows} rows saved to {out_path}")


if __name__ == "__main__":
    main()
