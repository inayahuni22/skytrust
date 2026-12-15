"""
Derive the tolerances for "which side is real" (the combiner's recovery step).

Question measured on HONEST data: if we take an aircraft's report (the anchor)
and project it forward in a straight line at its reported speed and heading,
how far off is the real position dt seconds later, and how much did the speed
change?

  aircraft: legit half A (Mendeley, split by ID, seed 7)
  drones:   honest-sim half A (latest simulator run)

Per time-gap group (0-10, 10-30, 30-60, 60-120, 120-300 s):
  tolerance = p99.9 x 1.5, position rounded up to 100 m (aircraft) / 5 m
  (drones), speed rounded up to 1 m/s.

Cap rule (fixed BEFORE running, never changed after seeing attack results):
  an episode expires at 300 s, or at the end of the last group whose position
  tolerance is <= 5 km, whichever comes first.

Step 2 confirms on half B: the share of honest pairs that pass.

Attack rows are never used here.

Usage (from the project root):
    python evaluation/fit_recovery.py
"""

import math

import numpy as np
import pandas as pd

from common import load_latest_sim, load_mendeley, split_ids

GROUPS = [(0, 10), (10, 30), (30, 60), (60, 120), (120, 300)]   # [lower, upper) s; last includes 300
# 0-10 s added before any attack result was seen: short gaps (drones report every
# 2 s) get their own, tighter tolerance instead of falling back on 10-30 s.
MARGIN = 1.5
CAP_M = 5000.0
M_PER_DEG_LAT = 111_320.0


def usable(df, alt_col):
    """Airborne reports with a position, speed and heading; one per position time."""
    d = df.copy()
    if "on_ground" in d:
        d = d[d.on_ground.astype(str).str.lower() != "true"]
    d = d.dropna(subset=["latitude", "longitude", "velocity", "true_track", "time_position"])
    return d.drop_duplicates(["icao24", "time_position"]).sort_values(["icao24", "time_position"])


def pairs(d, anchor_every=1):
    """Every (anchor, later) pair of one ID with 0 < dt <= 300 s: position error, speed change."""
    out = []
    for _, g in d.groupby("icao24"):
        t = g.time_position.to_numpy(float)
        lat, lon = g.latitude.to_numpy(float), g.longitude.to_numpy(float)
        v, trk = g.velocity.to_numpy(float), np.radians(g.true_track.to_numpy(float))
        for i in range(0, len(g), anchor_every):
            j = (t > t[i]) & (t - t[i] <= GROUPS[-1][1])
            if not j.any():
                continue
            dt = t[j] - t[i]
            m_lon = M_PER_DEG_LAT * math.cos(math.radians(lat[i]))
            # Predicted position, in metres east/north of the anchor
            pe, pn = v[i] * np.sin(trk[i]) * dt, v[i] * np.cos(trk[i]) * dt
            ae, an = (lon[j] - lon[i]) * m_lon, (lat[j] - lat[i]) * M_PER_DEG_LAT
            out.append(pd.DataFrame({"dt": dt, "pos_err": np.hypot(ae - pe, an - pn),
                                     "speed_chg": np.abs(v[j] - v[i])}))
    return pd.concat(out, ignore_index=True)


def group_of(dt):
    for k, (lo, hi) in enumerate(GROUPS):
        if lo <= dt < hi or (k == len(GROUPS) - 1 and dt == hi):
            return k
    return None


def derive(p, pos_round):
    p = p.assign(group=p.dt.map(group_of))
    table = []
    for k, (lo, hi) in enumerate(GROUPS):
        g = p[p.group == k]
        pos = math.ceil(np.percentile(g.pos_err, 99.9) * MARGIN / pos_round) * pos_round
        spd = math.ceil(np.percentile(g.speed_chg, 99.9) * MARGIN)
        table.append((hi, pos, spd))
        print(f"  {lo:>3}-{hi:<3} s: {len(g):>7} pairs | position error p99 {np.percentile(g.pos_err, 99):8.0f}"
              f"  p99.9 {np.percentile(g.pos_err, 99.9):8.0f} m -> tol {pos:>6} m | speed change p99.9 "
              f"{np.percentile(g.speed_chg, 99.9):5.1f} -> tol {spd} m/s")
    # Cap rule, applied mechanically
    kept = []
    for hi, pos, spd in table:
        if pos > CAP_M:
            break
        kept.append((hi, pos, spd))
    max_age = min(300, kept[-1][0]) if kept else 0
    print(f"  cap rule: groups with position tol <= {CAP_M:.0f} m: {len(kept)} -> episodes expire at {max_age} s")
    return kept, max_age


def confirm(p, table, max_age):
    p = p[p.dt <= max_age]
    ok = np.zeros(len(p), dtype=bool)
    lo = 0
    for hi, pos, spd in table:
        sel = (p.dt >= lo) & (p.dt <= hi) if hi == table[-1][0] else (p.dt >= lo) & (p.dt < hi)
        ok |= sel & (p.pos_err <= pos) & (p.speed_chg <= spd)
        lo = hi
    print(f"  half B: {ok.sum()} of {len(p)} honest pairs (dt <= {max_age} s) pass "
          f"({ok.mean():.3%}); fail {len(p) - ok.sum()}")


def main():
    df = load_mendeley()
    legit = usable(df[df.label == 0], "geoaltitude")
    half_a, half_b = split_ids(df[df.label == 0].icao24)
    sim, name = load_latest_sim()
    sim_u = usable(sim, "geo_altitude")
    sim_a, sim_b = split_ids(sim.icao24)

    print("AIRCRAFT, legit half A")
    a_table, a_age = derive(pairs(legit[legit.icao24.isin(half_a)]), 100)
    confirm(pairs(legit[legit.icao24.isin(half_b)]), a_table, a_age)

    print(f"\nDRONES, {name} half A (every 5th report as anchor)")
    d_table, d_age = derive(pairs(sim_u[sim_u.icao24.isin(sim_a)], 5), 5)
    confirm(pairs(sim_u[sim_u.icao24.isin(sim_b)], 5), d_table, d_age)

    print("\nConstants for skytrust/recovery.py (upper dt s, position tol m, speed tol m/s):")
    print(f"  aircraft: {a_table}, max_age {a_age}")
    print(f"  drone:    {d_table}, max_age {d_age}")


if __name__ == "__main__":
    main()
