"""
Fit the two independent-source checks for drones, split-half, on HONEST runs only.

RSS (per receiver; receiver positions are known, from receivers.csv):
  Step 1 (half A): fit rss = slope * log10(distance from the CLAIMED position)
         + intercept for each receiver. Step tolerance: the same 2-in-a-row shift
         statistic as for aircraft (evaluation/fit_receiver_rss.py), pooled over
         receivers, p99.9 x 1.5 rounded up to 0.5 dB.
  Step 2 (half B): false alarms of RssCheck with those numbers.

Network position:
  Step 1 (half A): run NetworkCheck with no tolerance; gap = distance to the
         latest fix minus the movement allowance. Tolerance = p99.9 x 1.5,
         rounded up to 10 m.
  Step 2 (half B): false alarms with that tolerance.

Usage (from the project root):
    python evaluation/fit_independent_drones.py
"""

import math

import numpy as np

from common import load_latest_sim, load_sim_table, run_check, split_ids
from fit_receiver_rss import step_stats
from skytrust.checks.network import NetworkCheck
from skytrust.checks.rss import RssCheck
from skytrust.checks.rss_model import fit_curve, slant_range_m

MARGIN = 1.5


def with_residuals(d, receivers, curves):
    d = d.copy()
    d["dist_m"] = np.nan
    d["residual"] = np.nan
    for rid, g in d.groupby("receiver_id"):
        rx = receivers[rid]
        dist = slant_range_m(g.latitude, g.longitude, g.geo_altitude, rx["latitude"], rx["longitude"],
                             rx["altitude"])
        d.loc[g.index, "dist_m"] = dist
        if rid in curves:
            slope, intercept = curves[rid]
            d.loc[g.index, "residual"] = g.rss - (slope * np.log10(np.maximum(dist, 1.0)) + intercept)
    return d


def main():
    sim, name = load_latest_sim()
    receivers = load_sim_table(name, "receivers").set_index("receiver_id").to_dict("index")
    network = load_sim_table(name, "network").to_dict("records")
    half_a, half_b = split_ids(sim.icao24)
    sim = sim.sort_values(["time_position"], kind="stable")
    A, B = sim[sim.icao24.isin(half_a)], sim[sim.icao24.isin(half_b)]
    print(f"{name}: {len(sim)} reports, {sim.rss.notna().sum()} with rss; halves of "
          f"{len(half_a)} / {len(half_b)} drones")

    print("\n" + "=" * 70 + "\nRSS, step 1: curves and step tolerance from half A\n" + "=" * 70)
    a = A[A.rss.notna()]
    a = with_residuals(a, receivers, {})
    curves = {}
    for rid, g in a.groupby("receiver_id"):
        curves[rid] = fit_curve(g.dist_m, g.rss)
        print(f"  {rid}: {len(g)} reports, distance {g.dist_m.min():.0f}-{g.dist_m.max():.0f} m, "
              f"slope {curves[rid][0]:.2f} dB/decade, intercept {curves[rid][1]:.2f}")
    a = with_residuals(a, receivers, curves)
    # Baselines are per drone AND receiver, as in the check
    keyed = a.assign(icao24=a.icao24 + "@" + a.receiver_id, time=a.time_position)
    st = step_stats(keyed)
    single, pair = st["shift"].dropna().abs(), st["pair"].dropna()
    step_tol = math.ceil(np.percentile(pair, 99.9) * MARGIN * 2) / 2
    print(f"  single |shift| p99 {np.percentile(single, 99):.2f}  p99.9 {np.percentile(single, 99.9):.2f}  "
          f"max {single.max():.2f} dB")
    print(f"  2-in-a-row     p99 {np.percentile(pair, 99):.2f}  p99.9 {np.percentile(pair, 99.9):.2f}  "
          f"max {pair.max():.2f} dB -> step tolerance {step_tol} dB")
    fitted = {rid: {"lat": receivers[rid]["latitude"], "lon": receivers[rid]["longitude"],
                    "alt": receivers[rid]["altitude"], "slope": round(c[0], 2), "intercept": round(c[1], 2),
                    "step_tol_db": step_tol} for rid, c in curves.items()}

    print("\nRSS, step 2: false alarms on half B")
    for label, df in (("half B (held out)", B), ("half A (reference)", A)):
        res = run_check(RssCheck(receivers=fitted), df)
        fl = res[res.verdict == "suspicious"]
        print(f"  {label}: verdicts {res.verdict.value_counts().to_dict()}; "
              f"suspicious on {fl.icao24.nunique()} drones")

    print("\n" + "=" * 70 + "\nNETWORK, step 1: tolerance from half A\n" + "=" * 70)
    res = run_check(NetworkCheck(network, tolerance_m=math.inf), A)
    gap = res.network_gap_m.dropna()
    tol = math.ceil(np.percentile(gap, 99.9) * MARGIN / 10) * 10
    print(f"  {len(gap)} reports with a fix; distance to fix p50 {res.network_distance_m.median():.0f} m; "
          f"gap p99 {np.percentile(gap, 99):.0f}  p99.9 {np.percentile(gap, 99.9):.0f}  max {gap.max():.0f} m "
          f"-> tolerance {tol} m")
    print("NETWORK, step 2: false alarms on half B")
    for label, df in (("half B (held out)", B), ("half A (reference)", A)):
        res = run_check(NetworkCheck(network, tolerance_m=tol), df)
        print(f"  {label}: verdicts {res.verdict.value_counts().to_dict()}; gap max {res.network_gap_m.max():.0f} m")

    print("\nConstants:")
    print(f"  rss.DRONE_RECEIVERS = {fitted}")
    print(f"  network.TOLERANCE_M = {tol}")


if __name__ == "__main__":
    main()
