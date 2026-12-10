"""
Collect real aircraft positions over Dubai from the OpenSky Network API.

Polls the /states/all endpoint every INTERVAL seconds for DURATION seconds
and appends one CSV row per aircraft per poll to data/opensky_<timestamp>.csv.

Usage (from the project root, with the venv active):
    python scripts/collect_opensky.py                    # 20 min, every 15 s
    python scripts/collect_opensky.py --duration 60      # quick 1-minute test

Authentication (optional):
    Anonymous access works but has a small daily credit limit.
    If you have an OpenSky API client, set these environment variables and
    the script will use them automatically:
        $env:OPENSKY_CLIENT_ID = "..."
        $env:OPENSKY_CLIENT_SECRET = "..."
"""

import argparse
import csv
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

# --- Settings -----------------------------------------------------------------

# Bounding box over Dubai (degrees)
LAT_MIN, LAT_MAX = 24.7, 25.5
LON_MIN, LON_MAX = 54.8, 55.8

API_URL = "https://opensky-network.org/api/states/all"
TOKEN_URL = (
    "https://auth.opensky-network.org/auth/realms/opensky-network"
    "/protocol/openid-connect/token"
)

# data/ folder lives next to scripts/ in the project root
DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# Columns we save. These follow OpenSky's "state vector" field order
# (indices 0-16), plus a timestamp of when *we* polled.
CSV_COLUMNS = [
    "poll_time",        # unix time when we received the response
    "api_time",         # unix time OpenSky says the snapshot is for
    "icao24",           # unique 24-bit transponder address (hex)
    "callsign",
    "origin_country",
    "time_position",    # unix time of the last position update
    "last_contact",     # unix time of the last message of any kind
    "longitude",
    "latitude",
    "baro_altitude",    # metres
    "on_ground",
    "velocity",         # ground speed, m/s
    "true_track",       # heading, degrees clockwise from north
    "vertical_rate",    # m/s
    "sensors",          # receiver IDs (usually empty for anonymous users)
    "geo_altitude",     # metres
    "squawk",
    "spi",
    "position_source",  # 0=ADS-B, 1=ASTERIX, 2=MLAT, 3=FLARM
]


# --- Helpers ------------------------------------------------------------------

def get_token():
    """Return an OAuth access token if credentials are set, else None (anonymous)."""
    client_id = os.environ.get("OPENSKY_CLIENT_ID")
    client_secret = os.environ.get("OPENSKY_CLIENT_SECRET")
    if not client_id or not client_secret:
        return None
    resp = requests.post(
        TOKEN_URL,
        data={
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
        },
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


def fetch_states(token):
    """Ask OpenSky for all aircraft inside the Dubai bounding box.

    Returns (api_time, list_of_state_vectors). The list can be empty.
    """
    params = {"lamin": LAT_MIN, "lamax": LAT_MAX, "lomin": LON_MIN, "lomax": LON_MAX}
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    resp = requests.get(API_URL, params=params, headers=headers, timeout=20)
    resp.raise_for_status()
    body = resp.json()
    return body.get("time"), body.get("states") or []


def state_to_row(poll_time, api_time, state):
    """Turn one OpenSky state vector (a list) into a dict matching CSV_COLUMNS."""
    row = {"poll_time": poll_time, "api_time": api_time}
    # state[0..16] map onto CSV_COLUMNS[2..18] in order
    for name, value in zip(CSV_COLUMNS[2:], state):
        row[name] = value
    # Callsigns come padded with spaces, e.g. "UAE123  "
    if row.get("callsign"):
        row["callsign"] = row["callsign"].strip()
    return row


# --- Main loop ----------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Collect OpenSky positions over Dubai.")
    parser.add_argument("--interval", type=int, default=15, help="seconds between polls")
    parser.add_argument("--duration", type=int, default=20 * 60, help="total run time in seconds")
    args = parser.parse_args()

    DATA_DIR.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_path = DATA_DIR / f"opensky_{stamp}.csv"

    token = get_token()
    print(f"Auth: {'OAuth client' if token else 'anonymous'}")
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
                    api_time, states = fetch_states(token)
                    poll_time = int(time.time())
                    for s in states:
                        writer.writerow(state_to_row(poll_time, api_time, s))
                    f.flush()  # make sure rows hit disk even if we crash later
                    total_rows += len(states)
                    clock = datetime.now().strftime("%H:%M:%S")
                    print(f"[{clock}] {len(states):3d} aircraft  (total rows: {total_rows})")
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
