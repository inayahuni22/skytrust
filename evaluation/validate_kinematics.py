"""
Validate the kinematic-consistency check, with split-half tolerance setting.

Step 1 (derive): run the check with tolerances switched off on HALF A of the
  legit aircraft (split by ID, fixed seed) and on half of the honest-sim drones.
  Measure the windowed errors; proposed tolerance = 99.9th percentile x 1.5.
Step 2 (confirm): with the tolerances in skytrust/checks/kinematics.py, count
  false alarms on HALF B (never used to derive) and on the other sim drones.
Step 3 (attacks, tolerances unchanged): labels 1 and 3 in the full stream,
  counted per event.

Attack rows are never used to set tolerances.

Usage (from the project root):
    python evaluation/validate_kinematics.py
"""

import copy
import math
import random

import pandas as pd

from common import LABELS, attack_events, load_latest_sim, load_mendeley, run_check
from skytrust.checks.kinematics import PROFILES, KinematicsCheck

MARGIN = 1.5
SEED = 7


def split_ids(ids):
    ids = sorted(set(ids))
    random.Random(SEED).shuffle(ids)
    return set(ids[: len(ids) // 2]), set(ids[len(ids) // 2:])


def measure(df, vehicle):
    """Windowed errors with tolerances switched off, and proposed tolerances."""
    off = copy.deepcopy(PROFILES)
    off[vehicle].update(speed_abs_tol=math.inf, heading_tol=math.inf)
    res = run_check(KinematicsCheck(off), df)
    res = res[res.speed_diff_ms.notna()].drop_duplicates(["icao24", "time_position"])
    prof = PROFILES[vehicle]

    # The error that would be flagged: both directions when straight, only "too fast" when turning
    turning = res.turning.fillna(False).astype(bool)
    err = res.speed_diff_ms.where(~turning, res.speed_diff_ms.clip(lower=0)).abs()
    fast = res.reported_speed_ms >= prof["min_heading_speed"]
    abs_tol = err[~fast].quantile(0.999) * MARGIN if (~fast).sum() else prof["speed_abs_tol"]
    rel_tol = (err[fast] / res.reported_speed_ms[fast]).quantile(0.999) * MARGIN
    heading = res.heading_diff_ms if "heading_diff_ms" in res else res.heading_diff_deg
    head_tol = heading.dropna().quantile(0.999) * MARGIN

    print(f"  windows measured: {len(res)} (slow: {(~fast).sum()}, fast: {fast.sum()}, "
          f"turning: {turning.sum()})")
    print(f"  slow-window speed error p99.9: {err[~fast].quantile(.999):.2f} m/s  "
          f"-> abs tol {abs_tol:.2f} m/s")
    print(f"  fast-window relative speed error p99.9: "
          f"{(err[fast] / res.reported_speed_ms[fast]).quantile(.999):.3f} -> rel tol {rel_tol:.3f}")
    print(f"  heading error p99.9: {heading.dropna().quantile(.999):.2f} deg -> tol {head_tol:.1f} deg")
    print(f"  (in code now: abs {prof['speed_abs_tol']}, rel {prof['speed_rel_tol']}, "
          f"heading {prof['heading_tol']})")


def false_alarms(df, label):
    res = run_check(KinematicsCheck(), df)
    flagged = res[res.verdict == "suspicious"]
    events = flagged.drop_duplicates(["icao24", "time_position"])
    print(f"  {label}: {len(res)} rows, verdicts {res.verdict.value_counts().to_dict()}, "
          f"flagged rows {len(flagged)} on {flagged.icao24.nunique()} IDs")
    for _, r in events.head(10).iterrows():
        print(f"    {r.icao24} t={r.time_position}: {r.reason}")
    return res


def main():
    df = load_mendeley()
    legit = df[df.label == 0].sort_values(["icao24", "time"], kind="stable")
    half_a, half_b = split_ids(legit.icao24)
    sim, sim_name = load_latest_sim()
    sim = sim.sort_values(["icao24", "time_position"])
    sim_a, sim_b = split_ids(sim.icao24)

    print("=" * 70)
    print("STEP 1: derive tolerances (legit half A, sim half A)")
    print("=" * 70)
    print(f"aircraft, legit half A ({len(half_a)} aircraft):")
    measure(legit[legit.icao24.isin(half_a)], "aircraft")
    print(f"drones, {sim_name} half A ({len(sim_a)} drones):")
    measure(sim[sim.icao24.isin(sim_a)], "drone")

    print("\n" + "=" * 70)
    print("STEP 2: false alarms with the tolerances in the code")
    print("=" * 70)
    false_alarms(legit[legit.icao24.isin(half_b)], f"legit half B ({len(half_b)} aircraft)")
    false_alarms(legit[legit.icao24.isin(half_a)], f"legit half A ({len(half_a)} aircraft, for reference)")
    false_alarms(sim[sim.icao24.isin(sim_b)], f"sim half B ({len(sim_b)} drones)")

    print("\n" + "=" * 70)
    print("STEP 3: attacks in the full stream, per event (tolerances unchanged)")
    print("=" * 70)
    res = run_check(KinematicsCheck(), df.sort_values(["time"], kind="stable"))
    print(pd.crosstab(res.label.map(LABELS), res.verdict, margins=True, margins_name="total").to_string())
    for label in (1, 3):
        events = attack_events(res, label)
        caught = events[events.verdict == "suspicious"].event.unique()
        print(f"\n{LABELS[label]}: {len(caught)} of {events.event.nunique()} events caught "
              f"({len(caught) / events.event.nunique():.0%})")
        if len(caught):
            hits = events[events.event.isin(caught) & (events.verdict == "suspicious")]
            print(hits.drop_duplicates("event")[["icao24", "time", "reason"]].head(8).to_string())
    fl = res[(res.label == 0) & (res.verdict == "suspicious")]
    attacked = set(res[res.label > 0].icao24)
    print(f"\nlegit rows flagged in the mixed stream: {len(fl)}, "
          f"on attacked aircraft: {fl.icao24.isin(attacked).sum()}")


if __name__ == "__main__":
    main()
