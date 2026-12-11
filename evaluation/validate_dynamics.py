"""
Validate the dynamics check (impossible speed/heading changes).

Part A: false alarms on honest data
  - Mendeley legit rows (label 0), aircraft profile
  - latest honest simulator output, drone profile
Part B: velocity-drift attacks (label 3) in the full stream, counted PER EVENT
  (one event = one consecutive run of label-3 rows on one aircraft).
  Thresholds are not changed here.

Usage (from the project root):
    python evaluation/validate_dynamics.py
"""

import pandas as pd

from common import LABELS, attack_events, load_latest_sim, load_mendeley, run_check
from skytrust.checks.dynamics import DynamicsCheck


def describe_rates(res, label):
    """Max / percentiles of the observed change rates in an honest run."""
    gap = res.time_gap_s
    if "speed_change_ms" in res:
        accel = (res.speed_change_ms / gap).dropna()
        print(f"  {label} speed change m/s2: max {accel.max():.2f}  "
              f"p99.9 {accel.quantile(.999):.2f}  p99 {accel.quantile(.99):.2f}")
    if "turn_deg" in res:
        turn = (res.turn_deg / gap).dropna()
        print(f"  {label} turn rate deg/s:   max {turn.max():.2f}  "
              f"p99.9 {turn.quantile(.999):.2f}  p99 {turn.quantile(.99):.2f}")
    if "velocity_change_ms" in res:
        vec = (res.velocity_change_ms / gap).dropna()
        print(f"  {label} velocity-vector change m/s2: max {vec.max():.2f}  "
              f"p99.9 {vec.quantile(.999):.2f}  p99 {vec.quantile(.99):.2f}")


def part_a(df):
    print("=" * 70)
    print("PART A: false alarms on honest data")
    print("=" * 70)
    legit = df[df.label == 0].sort_values(["icao24", "time"], kind="stable")
    res = run_check(DynamicsCheck(), legit)
    print(f"Mendeley legit: {len(res)} rows, {res.icao24.nunique()} aircraft, "
          f"verdicts {res.verdict.value_counts().to_dict()}")
    describe_rates(res, "legit")
    flagged = res[res.verdict == "suspicious"].drop_duplicates(["icao24", "last_contact"])
    print(f"  flagged legit events: {len(flagged)}")
    for _, r in flagged.iterrows():
        print(f"    {r.icao24} ({r.callsign}) t={r.time}: {r.reason}  "
              f"[on_ground={r.on_ground}, alt={r.baroaltitude}]")

    sim, name = load_latest_sim()
    sim = sim.sort_values(["icao24", "time_position"])
    sres = run_check(DynamicsCheck(), sim)
    print(f"\nhonest sim ({name}): {len(sres)} rows, verdicts {sres.verdict.value_counts().to_dict()}")
    describe_rates(sres, "sim")
    for _, r in sres[sres.verdict == "suspicious"].iterrows():
        print(f"    {r.icao24} t={r.time_position}: {r.reason}")


def part_b(df):
    print("\n" + "=" * 70)
    print("PART B: velocity drift (label 3), full stream, per event")
    print("=" * 70)
    stream = df.sort_values(["time"], kind="stable")
    res = run_check(DynamicsCheck(), stream)
    print(pd.crosstab(res.label.map(LABELS), res.verdict, margins=True, margins_name="total").to_string())

    events = attack_events(res, label=3)
    rows = []
    for event, ev in events.groupby("event"):
        hits = ev[ev.verdict == "suspicious"]
        rows.append({
            "event": event, "rows": len(ev),
            "caught": len(hits) > 0,
            "delay_s": (hits.time.min() - ev.time.min()) if len(hits) else None,
            "first_reason": hits.reason.iloc[0] if len(hits) else "",
        })
    summary = pd.DataFrame(rows)
    caught = summary[summary.caught]
    print(f"\nvelocity-drift events: {len(summary)}   caught: {len(caught)} "
          f"({len(caught) / len(summary):.0%})")
    if len(caught):
        print(f"detection delay (s from event start): "
              f"{caught.delay_s.value_counts().sort_index().to_dict()}")
    missed = summary[~summary.caught]
    if len(missed):
        # Why missed? Look at the verdict on each missed event's first row.
        first = events[events.event.isin(missed.event)].groupby("event").head(1)
        print(f"missed events, verdict on first attack row: {first.verdict.value_counts().to_dict()}")
        print(f"missed events, reasons on first row: {first.reason.value_counts().head(5).to_dict()}")

    # Legit rows flagged in the mixed stream (e.g. the drop back when an attack ends)
    fl = res[(res.label == 0) & (res.verdict == "suspicious")]
    prev_label = res.sort_values(["icao24", "time"]).groupby("icao24").label.shift()
    print(f"\nlegit rows flagged in the mixed stream: {len(fl)}; "
          f"previous row was an attack row: {(prev_label[fl.index] > 0).sum()}")


if __name__ == "__main__":
    data = load_mendeley()
    part_a(data)
    part_b(data)
