"""
Validate the RSS (independent-source) check.

Constants (receiver, curve, 5.5 dB tolerance) come from evaluation/fit_receiver_rss.py,
legit half A only. This script changes nothing; it measures:

Step 1: false alarms on legit half B (never used to derive), half A for reference.
        MAIN result: near-ground gate OFF (the default).
        POST-HOC line: gate ON. The gate was chosen after seeing half B's false
        alarms, so half B is no longer an independent test of it.
Step 2: attacks in the full stream, per event, with detection delay.
Step 3: all four checks per event, and what ONLY the RSS check catches.

Usage (from the project root):
    python evaluation/validate_rss.py
"""

import pandas as pd

from common import LABELS, attack_events, load_mendeley, run_check, split_ids
from skytrust.checks.dynamics import DynamicsCheck
from skytrust.checks.kinematics import KinematicsCheck
from skytrust.checks.movement import MovementCheck
from skytrust.checks.rss import RssCheck

GATE_ON = {"near_ground_gate": True}


def flag_runs(res):
    """Number of separate flagged stretches (consecutive suspicious rows per aircraft)."""
    s = res.sort_values(["icao24", "time"], kind="stable")
    sus = s.verdict == "suspicious"
    starts = sus & ~sus.groupby(s.icao24).shift(fill_value=False)
    return int(starts.sum())


def false_alarms(df, name, config=None):
    res = run_check(RssCheck(config), df.sort_values(["time"], kind="stable"))
    fl = res[res.verdict == "suspicious"]
    counts = res.verdict.value_counts()
    print(f"  {name}: {len(res)} rows | ok {counts.get('ok', 0)}, unknown {counts.get('unknown', 0)}, "
          f"suspicious {len(fl)} rows = {flag_runs(res)} flagged stretches on {fl.icao24.nunique()} aircraft")
    for _, r in fl.drop_duplicates("icao24").head(6).iterrows():
        print(f"    {r.icao24} alt {r.geoaltitude:.0f} m, {r.distance_km} km, v {r.velocity:.0f} m/s: "
              f"shift {r.shift_db:+.1f} dB")
    return res


def per_event(res, label):
    """Events of one label: caught or not, and delay from event start to first flag."""
    ev = attack_events(res, label)
    out = []
    for name, g in ev.groupby("event"):
        hit = g[g.verdict == "suspicious"]
        out.append((name, len(hit) > 0, hit.time.min() - g.time.min() if len(hit) else None))
    return pd.DataFrame(out, columns=["event", "caught", "delay_s"])


def attacks(df, config, title):
    print(f"\n-- {title} --")
    res = run_check(RssCheck(config), df.sort_values(["time"], kind="stable"))
    print(pd.crosstab(res.label.map(LABELS), res.verdict, margins=True, margins_name="total").to_string())
    for label in (1, 2, 3):
        e = per_event(res, label)
        c = e[e.caught]
        print(f"  {LABELS[label]}: {len(c)} of {len(e)} events caught ({len(c) / len(e):.0%}); "
              f"delay median {c.delay_s.median():.0f} s, max {c.delay_s.max():.0f} s" if len(c)
              else f"  {LABELS[label]}: 0 of {len(e)} events caught")
    fl = res[(res.label == 0) & (res.verdict == "suspicious")]
    attacked = set(res[res.label > 0].icao24)
    print(f"  legit rows flagged in the mixed stream: {len(fl)} "
          f"({fl.icao24.isin(attacked).sum()} on attacked aircraft)")
    return res


def main():
    df = load_mendeley()
    legit = df[df.label == 0]
    half_a, half_b = split_ids(legit.icao24)

    print("=" * 70 + "\nSTEP 1: false alarms on legit rows\n" + "=" * 70)
    print("MAIN (gate off, the default):")
    false_alarms(legit[legit.icao24.isin(half_b)], f"half B ({len(half_b)} aircraft)")
    false_alarms(legit[legit.icao24.isin(half_a)], f"half A ({len(half_a)} aircraft, reference)")
    print("POST-HOC (near-ground gate on, chosen after seeing half B):")
    false_alarms(legit[legit.icao24.isin(half_b)], "half B", GATE_ON)
    false_alarms(legit[legit.icao24.isin(half_a)], "half A", GATE_ON)

    print("\n" + "=" * 70 + "\nSTEP 2: attacks, per event (constants unchanged)\n" + "=" * 70)
    res = attacks(df, None, "MAIN: gate off")
    attacks(df, GATE_ON, "POST-HOC: gate on")

    print("\n" + "=" * 70 + "\nSTEP 3: four checks per event (gate off)\n" + "=" * 70)
    stream = df.sort_values(["time"], kind="stable")
    verdicts = {"rss": res.verdict}
    for name, check in (("movement", MovementCheck()), ("dynamics", DynamicsCheck()),
                        ("kinematics", KinematicsCheck())):
        verdicts[name] = run_check(check, stream).verdict
    all_res = stream.copy()
    for name, v in verdicts.items():
        all_res[name] = v.reindex(all_res.index) == "suspicious"

    rows = []
    others = ["movement", "dynamics", "kinematics"]
    for label in (1, 2, 3):
        ev = attack_events(all_res, label)
        caught = ev.groupby("event")[others + ["rss"]].any()
        rss_only = caught.rss & ~caught[others].any(axis=1)
        rows.append({"attack": LABELS[label], "events": len(caught),
                     **{c: int(caught[c].sum()) for c in others + ["rss"]},
                     "rss-only": int(rss_only.sum()),
                     "any (3 checks)": int(caught[others].any(axis=1).sum()),
                     "any (4 checks)": int(caught.any(axis=1).sum())})
        if rss_only.any():
            hits = ev[ev.event.isin(caught.index[rss_only]) & ev.rss]
            first = hits.drop_duplicates("event").join(res[["shift_db", "distance_km"]])
            print(f"  {LABELS[label]}, caught only by rss (first flag): shift "
                  f"median {first.shift_db.abs().median():.1f} dB, "
                  f"min {first.shift_db.abs().min():.1f} dB")
    print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    main()
