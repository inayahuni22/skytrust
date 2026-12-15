"""
Generate simulated drone traffic over Dubai and plot it on a map.

Writes an HONEST run to data/sim/honest/<stamp>_s<seed>/:
  reports.csv     position reports (collector columns + msg_id, rss, receiver_id)
  routes.csv      filed routes (one row per waypoint, with declared corridor)
  network.csv     independent network-position fixes
  receivers.csv   our receivers (known positions)
  truth.csv       ground truth per message (evaluation only; checks never read it)
  map.png         map of flown tracks over OpenStreetMap tiles

Honest runs are the ONLY data used to set thresholds. Seeds >= 1000 are
reserved for attack runs (scripts/inject_attacks.py) and refused here.

Usage (from the project root, with the venv active):
    python scripts/generate_sim_traffic.py                  # 10 drones, 20 min
    python scripts/generate_sim_traffic.py --drones 25 --minutes 60 --seed 7

Map tiles: downloaded from tile.openstreetmap.org and cached in data/tiles/,
following the OSM tile policy (identifying User-Agent, low volume, attribution).
If tiles can't be downloaded, the map is drawn without a background.
"""

import argparse
import csv
import io
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import matplotlib
matplotlib.use("Agg")                # draw to file, no window
import matplotlib.pyplot as plt
import requests
from PIL import Image

# Let this script import the skytrust package from the project root
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from skytrust.sim.drones import (AIRPORTS, NETWORK_COLUMNS, NO_FLY_RADIUS_M, REPORT_COLUMNS,  # noqa: E402
                                  ROUTE_COLUMNS, TRUTH_COLUMNS, simulate)
from skytrust.sim.radio import receivers_table  # noqa: E402

HONEST_DIR = ROOT / "data" / "sim" / "honest"
ATTACK_SEED_MIN = 1000
TILE_DIR = ROOT / "data" / "tiles"
TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
HEADERS = {"User-Agent": "SkyTrust/0.1 (student research project)"}
PATTERN_COLOURS = {"delivery": "tab:blue", "inspection": "tab:orange", "survey": "tab:green"}


# --- Writing CSVs -------------------------------------------------------------

def write_csv(path, rows, columns):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


# --- OpenStreetMap background -------------------------------------------------
# OSM tiles are 256x256 images on a grid; at zoom z the world is 2^z tiles wide.

def lonlat_to_tile(lon, lat, z):
    """Fractional tile x/y for a lon/lat (standard Web Mercator formula)."""
    n = 2 ** z
    x = (lon + 180) / 360 * n
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    return x, y


def tile_to_lonlat(x, y, z):
    """Lon/lat of a tile corner (inverse of the above)."""
    n = 2 ** z
    lon = x / n * 360 - 180
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    return lon, lat


def get_tile(z, x, y):
    """Return one tile as a PIL image, from the cache or downloaded once."""
    path = TILE_DIR / f"{z}_{x}_{y}.png"
    if not path.exists():
        TILE_DIR.mkdir(parents=True, exist_ok=True)
        resp = requests.get(TILE_URL.format(z=z, x=x, y=y), headers=HEADERS, timeout=20)
        resp.raise_for_status()
        path.write_bytes(resp.content)
        time.sleep(0.1)                  # be gentle with the tile server
    return Image.open(io.BytesIO(path.read_bytes())).convert("RGB")


def basemap(lon_min, lon_max, lat_min, lat_max, max_tiles=30):
    """Stitch OSM tiles covering the area. Returns (image, extent) or None."""
    # Pick the most detailed zoom that needs at most max_tiles tiles
    for z in range(15, 8, -1):
        x0, y0 = (int(v) for v in lonlat_to_tile(lon_min, lat_max, z))   # top-left
        x1, y1 = (int(v) for v in lonlat_to_tile(lon_max, lat_min, z))   # bottom-right
        if (x1 - x0 + 1) * (y1 - y0 + 1) <= max_tiles:
            break
    try:
        canvas = Image.new("RGB", ((x1 - x0 + 1) * 256, (y1 - y0 + 1) * 256))
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                canvas.paste(get_tile(z, x, y), ((x - x0) * 256, (y - y0) * 256))
    except requests.RequestException as e:
        print(f"Could not download map tiles ({e}); drawing without background.")
        return None
    left, top = tile_to_lonlat(x0, y0, z)
    right, bottom = tile_to_lonlat(x1 + 1, y1 + 1, z)
    return canvas, (left, right, bottom, top)


# --- Plot ---------------------------------------------------------------------

def plot(reports, routes, out_path):
    lats = [r["latitude"] for r in reports] + [w["latitude"] for w in routes]
    lons = [r["longitude"] for r in reports] + [w["longitude"] for w in routes]
    pad = 0.01
    lon_min, lon_max = min(lons) - pad, max(lons) + pad
    lat_min, lat_max = min(lats) - pad, max(lats) + pad

    fig, ax = plt.subplots(figsize=(12, 12))
    bg = basemap(lon_min, lon_max, lat_min, lat_max)
    if bg:
        img, extent = bg
        ax.imshow(img, extent=extent, alpha=0.8)
        ax.text(0.99, 0.01, "© OpenStreetMap contributors", transform=ax.transAxes,
                ha="right", va="bottom", fontsize=8, backgroundcolor="white")

    # Flown tracks (noisy reported positions), one line per drone
    by_drone = {}
    for r in reports:
        by_drone.setdefault(r["icao24"], []).append(r)
    for icao, rows in by_drone.items():
        colour = PATTERN_COLOURS[rows[0]["pattern"]]
        ax.plot([r["longitude"] for r in rows], [r["latitude"] for r in rows],
                color=colour, linewidth=1, alpha=0.9)
        ax.annotate(rows[0]["callsign"], (rows[0]["longitude"], rows[0]["latitude"]),
                    fontsize=8, fontweight="bold")

    # Filed waypoints as small black dots
    ax.scatter([w["longitude"] for w in routes], [w["latitude"] for w in routes],
               s=6, color="black", zorder=3, label="filed waypoints")

    # Airport no-fly circles (if they're in view)
    for name, (alat, alon) in AIRPORTS.items():
        r_lat = NO_FLY_RADIUS_M / 111_320
        r_lon = r_lat / math.cos(math.radians(alat))
        circle = matplotlib.patches.Ellipse((alon, alat), 2 * r_lon, 2 * r_lat,
                                            fill=False, color="red", linestyle="--")
        ax.add_patch(circle)
        ax.annotate(f"{name} no-fly", (alon, alat), color="red", ha="center")

    for pattern, colour in PATTERN_COLOURS.items():
        ax.plot([], [], color=colour, label=pattern)
    ax.legend(loc="upper left")
    ax.set_xlim(lon_min, lon_max)
    ax.set_ylim(lat_min, lat_max)
    ax.set_aspect(1 / math.cos(math.radians((lat_min + lat_max) / 2)))  # undistort
    ax.set_xlabel("longitude")
    ax.set_ylabel("latitude")
    ax.set_title(f"Simulated drone traffic: {len(by_drone)} drones, {len(reports)} reports")
    fig.savefig(out_path, dpi=110, bbox_inches="tight")
    plt.close(fig)


# --- Main ---------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Generate simulated drone traffic.")
    parser.add_argument("--drones", type=int, default=10)
    parser.add_argument("--minutes", type=float, default=20)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--wind", type=float, default=None,
                        help="mean wind speed in m/s (default: random, 2-10)")
    args = parser.parse_args()
    if args.seed >= ATTACK_SEED_MIN:
        raise SystemExit(f"seeds >= {ATTACK_SEED_MIN} are reserved for attack runs")

    start = time.time()                  # timestamps start "now"
    run = simulate(args.drones, args.minutes * 60, start, args.seed, args.wind)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out = HONEST_DIR / f"{stamp}_s{args.seed}"
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / "reports.csv", run.reports, REPORT_COLUMNS)
    write_csv(out / "routes.csv", run.routes, ROUTE_COLUMNS)
    write_csv(out / "network.csv", run.network, NETWORK_COLUMNS)
    write_csv(out / "truth.csv", run.truth, TRUTH_COLUMNS)
    rx = receivers_table()
    write_csv(out / "receivers.csv", rx, list(rx[0]))
    with_rss = sum(r["rss"] is not None for r in run.reports)
    print(f"wind {run.wind_ms:.1f} m/s; {len(run.reports)} reports ({with_rss} with rss), "
          f"{len(run.routes)} waypoints, {len(run.network)} network fixes -> {out}")

    plot(run.reports, run.routes, out / "map.png")


if __name__ == "__main__":
    main()
