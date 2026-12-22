"""
Collect live aircraft positions over Dubai from the adsb.lol ADS-B API.

The API client (endpoint, limits, unit conversion) is in skytrust/adsb.py.
adsb.lol allows 500 requests/day without a key; a 20-minute run at the
default 15 s interval uses 80 requests.

Output: data/adsb_<timestamp>.csv, using the same column names as
collect_opensky.py (converted to the same units: metres, m/s), plus a few extras.

Usage (from the project root, with the venv active):
    python scripts/collect_adsb.py                    # 20 min, every 15 s
    python scripts/collect_adsb.py --duration 60      # quick 1-minute test
"""

import argparse
import csv
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# The API client lives in the package so the live API feed uses the same code.
from skytrust.adsb import (  # noqa: E402
    CENTER_LAT, CENTER_LON, CSV_COLUMNS, RADIUS_NM, SOURCE, aircraft_to_row, fetch_aircraft, in_box)

DATA_DIR = ROOT / "data"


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
