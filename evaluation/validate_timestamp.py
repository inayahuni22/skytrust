"""
Validate the timestamp/replay and duplicate-ID checks on HONEST data only,
split-half. No attack rows are read (Mendeley label 0 only, honest sim run only).

Timestamp check
  Step 1 (half A): message age (arrival - last_contact), future stamps and
    backwards position-time steps, per vehicle class. Rule: tolerance =
    p99.9 x 1.5, rounded up; where honest data never fails (p99.9 = 0) the
    stated floor in skytrust/checks/timestamp.py is used. Also: how often an
    honest message with a NEW position time exactly repeats an older one.
  Step 2 (half B, never used in step 1): false alarms with the code's values.
Duplicate-ID check
  Uses the movement check's validated limits; 30 s window and 2 messages per
  track are design choices. Must give 0 false alarms on half A and half B; how
  often an honest ID shows a second track at all is reported.

Usage (from the project root):
    python evaluation/validate_timestamp.py
"""

import math

import numpy as np
import pandas as pd

from common import load_latest_sim, load_mendeley, run_check, split_ids
from skytrust.checks.duplicate_id import DuplicateIdCheck
from skytrust.checks.timestamp import LIMITS, TimestampCheck

MARGIN = 1.5


def honest_sets():
    df = load_mendeley()
    legit = df[df.label == 0].sort_values(["time"], kind="stable")
    la, lb = split_ids(legit.icao24)
    sim, name = load_latest_sim()
    sim = sim.assign(time=sim.poll_time).sort_values(["time"], kind="stable")   # arrival clock
    sa, sb = split_ids(sim.icao24)
    return {"aircraft": (legit[legit.icao24.isin(la)], legit[legit.icao24.isin(lb)]),
            "drone": (sim[sim.icao24.isin(sa)], sim[sim.icao24.isin(sb)])}, name


def rule(values):
    p999 = float(np.percentile(values, 99.9)) if len(values) else 0.0
    return p999, math.ceil(p999 * MARGIN)


def derive(vclass, a):
    claimed = a.last_contact.fillna(a.time_position)
    age = (a.time - claimed).dropna()
    back = (a.groupby("icao24").time_position.cummax() - a.time_position).dropna()
    lim = LIMITS[vclass]
    print(f"  {vclass}: {len(a)} rows, {a.icao24.nunique()} IDs")
    for label, vals, key in (("age (too old)", age.clip(lower=0), "max_age_s"),
                             ("future stamp", (-age).clip(lower=0), "max_future_s"),
                             ("backwards step", back, "max_backwards_s")):
        p999, tol = rule(vals)
        print(f"    {label}: max {vals.max():.1f} s, p99.9 {p999:.1f} -> x{MARGIN} = {tol} s; "
              f"code {lim[key]:.0f} s" + ("  (floor: honest data never fails)" if p999 == 0 else ""))


def false_alarms(check_cls, d, label):
    res = run_check(check_cls(), d)
    counts = res.verdict.value_counts().to_dict()
    sus = res[res.verdict == "suspicious"]
    print(f"    {label}: {len(res)} rows, {d.icao24.nunique()} IDs, verdicts {counts}; "
          f"SUSPICIOUS {len(sus)} on {sus.icao24.nunique()} IDs")
    for _, r in sus.head(8).iterrows():
        print(f"      {r.icao24} t={r.time:.0f}: {r.reason}")
    return res


def main():
    sets, name = honest_sets()
    print(f"Honest data: Mendeley label 0 + sim run {name}\n")

    print("TIMESTAMP, STEP 1: half A")
    for vclass, (a, _) in sets.items():
        derive(vclass, a)

    print("\nTIMESTAMP, STEP 2: false alarms")
    for vclass, (a, b) in sets.items():
        res = false_alarms(TimestampCheck, b, f"{vclass} half B (held out)")
        unknown = res[res.verdict == "unknown"].reason.str.split(";").str[-1].str.strip().str[:60]
        print("      unknown reasons: " + ", ".join(f"{k} {v}" for k, v in unknown.value_counts().head(4).items()))
        false_alarms(TimestampCheck, a, f"{vclass} half A (reference)")

    print("\nDUPLICATE-ID: false alarms")
    for vclass, (a, b) in sets.items():
        for label, d in (("half B (held out)", b), ("half A (reference)", a)):
            res = false_alarms(DuplicateIdCheck, d, f"{vclass} {label}")
            second = res[res.reason.str.startswith("a second position")]
            print(f"      second-track moments: {len(second)} rows on {second.icao24.nunique()} IDs; "
                  f"distance max {second.tracks_apart_m.max() if len(second) else 0:.0f} m")


if __name__ == "__main__":
    main()
