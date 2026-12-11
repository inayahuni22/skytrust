"""
Validate the impossible-movement check on the ADS-B Message Injection Attacks Dataset.

Part A (threshold validation): run the check on LEGIT rows only (label 0) and
report the implied-speed distribution and every legit pair that gets flagged,
i.e. the false alarms on honest data.

Part B (detection, thresholds unchanged): run the check on the full stream
(all labels, in time order, as a receiver would see it) and count how many
label-1 (path modification) rows are flagged.

Usage (from the project root):
    python scripts/download_datasets.py        # once
    python evaluation/validate_movement.py
"""

import pandas as pd

from common import LABELS, load_mendeley, run_check, unique_jumps
from skytrust.checks.movement import MovementCheck


def part_a(df):
    print("=" * 70)
    print("PART A: legit rows only (label 0) - false alarms on honest data")
    print("=" * 70)
    legit = df[df.label == 0].sort_values(["icao24", "time"], kind="stable")
    res = run_check(MovementCheck(), legit)

    pairs = res[res.implied_speed_ms.notna()]   # comparisons with a positive time gap
    speeds = pairs.implied_speed_ms
    print(f"rows: {len(res)}   aircraft: {res.icao24.nunique()}   "
          f"pairs compared (positive time gap): {len(pairs)}")
    print(f"implied speed  max: {speeds.max():.1f} m/s   "
          f"99.9th pct: {speeds.quantile(0.999):.1f} m/s   "
          f"99th pct: {speeds.quantile(0.99):.1f} m/s   median: {speeds.median():.1f} m/s")
    print(f"reported velocity max (for comparison): {legit.velocity.max():.1f} m/s")
    print("\nverdicts:", res.verdict.value_counts().to_dict())

    flagged = res[res.verdict == "suspicious"]
    jumps = unique_jumps(flagged)
    print(f"\nflagged legit rows: {len(flagged)}  (unique jumps: {len(jumps)})")
    for idx in jumps.index:
        r = res.loc[idx]
        track = res[res.icao24 == r.icao24]
        pos = track.index.get_loc(idx)
        context = track.iloc[max(0, pos - 2): pos + 2][
            ["time", "time_position", "latitude", "longitude", "velocity", "verdict"]]
        print(f"\n--- {r.icao24} ({r.callsign}) at time {r.time}: {r.reason}")
        print(context.to_string())


def part_b(df):
    print("\n" + "=" * 70)
    print("PART B: full stream (all labels, time order) - thresholds unchanged")
    print("=" * 70)
    res = run_check(MovementCheck(), df.sort_values(["time"], kind="stable"))
    table = pd.crosstab(res.label.map(LABELS), res.verdict, margins=True, margins_name="total")
    print(table.to_string())

    l1 = res[res.label == 1]
    flagged = l1[l1.verdict == "suspicious"]
    jumps = unique_jumps(flagged)
    print(f"\nlabel 1 (path modification): {len(flagged)} of {len(l1)} rows flagged "
          f"({len(flagged) / len(l1):.1%}); {l1.latitude.isna().sum()} label-1 rows have no position")
    print(f"  from {len(jumps)} unique jumps on {flagged.icao24.nunique()} of "
          f"{l1.icao24.nunique()} attacked aircraft")
    first = l1.groupby("icao24").head(1)
    print(f"  verdict on each aircraft's first attack row: {first.verdict.value_counts().to_dict()}")
    print(jumps[["icao24", "time", "reason"]].to_string())

    # Legit rows flagged in the mixed stream: caused by attacks on the same aircraft?
    fl = res[(res.label == 0) & (res.verdict == "suspicious")]
    attacked = set(res[res.label.isin([1, 3])].icao24)
    print(f"\nlegit rows flagged in the mixed stream: {len(fl)}, "
          f"on aircraft that are also attacked: {fl.icao24.isin(attacked).sum()}, "
          f"unique jumps: {len(unique_jumps(fl))}")


if __name__ == "__main__":
    data = load_mendeley()
    part_a(data)
    part_b(data)
