"""
Evaluate the verdict combiner (all eight checks together). Nothing is tuned here.

Step 1: false alarms on legit half B (aircraft) and sim half B (drones), plus
        how the labels are spread (Trusted / Consistent / Unknown / Suspicious).
Step 2: attacks in the full Mendeley stream, per event: combined vs each check,
        detection delay.
Step 3: "which side is real" (recovery), same stream run with it OFF and ON.
        Leads with what must be 0: attack rows wrongly cleared, and attack
        events lost (caught without recovery, missed with it); every case is
        listed. Then: legit rows on attacked aircraft cleared.

Every Mendeley result is reported twice: near-ground gate OFF (the default, main
result) and ON (post-hoc rule, chosen after seeing half B; see NOTES.md).

Usage (from the project root):
    python evaluation/validate_combined.py                 # all steps
    python evaluation/validate_combined.py --honest-only   # step 1 only, no attack rows
"""

import sys

import pandas as pd

from common import (LABELS, attack_events, load_latest_sim, load_mendeley, load_sim_routes,
                    load_sim_table, split_ids)
from skytrust.checks.route import load_routes
from skytrust.combiner import Combiner

CHECKS = ["movement", "dynamics", "kinematics", "rss", "route", "network", "timestamp", "duplicate_id"]
COL = {c: f"{c}_verdict" for c in CHECKS}     # 'rss' is already a data column
GATE = {"off (main)": None, "on (post-hoc)": {"near_ground_gate": True}}


def run(df, sort_col, **kwargs):
    """Run the combiner over df in time order; one column per check plus the combined label."""
    d = df.sort_values([sort_col], kind="stable")
    comb = Combiner(**kwargs)
    run.last = comb
    rows = []
    for rep in d.to_dict("records"):
        dec = comb.process(rep)
        rows.append({"combined": dec.label.value, "reason": "; ".join(dec.reasons),
                     **{COL[c]: dec.results[c].verdict.value for c in CHECKS}})
    return d.join(pd.DataFrame(rows, index=d.index))


def stretches(res, time_col):
    """Separate flagged stretches: runs of consecutive suspicious rows per aircraft."""
    s = res.sort_values(["icao24", time_col], kind="stable")
    sus = s.combined == "suspicious"
    return int((sus & ~sus.groupby(s.icao24).shift(fill_value=False)).sum())


def false_alarms(res, name, time_col):
    fl = res[res.combined == "suspicious"]
    labels = res.combined.value_counts().to_dict()
    print(f"  {name}: {len(res)} rows, labels {labels}")
    print(f"    suspicious: {len(fl)} rows = {stretches(res, time_col)} stretches on "
          f"{fl.icao24.nunique()} of {res.icao24.nunique()} IDs; by check: "
          + ", ".join(f"{c} {(fl[COL[c]] == 'suspicious').sum()}" for c in CHECKS))


def caught_events(res):
    out = {}
    for label in (1, 2, 3):
        ev = attack_events(res, label)
        out.update((ev.event[ev.combined == "suspicious"]).drop_duplicates().map(lambda e: (e, label)).tolist())
    return out


def recovery_effect(df, cfg):
    """Compare the same stream without and with recovery; list every attack row/event it lost."""
    base = run(df, "time", rss_config=cfg, recovery=False)
    rec = run(df, "time", rss_config=cfg, recovery=True)
    episodes = run.last.episodes
    was, now = base.combined == "suspicious", rec.combined.reindex(base.index) == "suspicious"
    wrong = base[(base.label > 0) & was & ~now]
    print(f"ATTACK ROWS WRONGLY CLEARED: {len(wrong)}")
    for idx, r in wrong.iterrows():
        print(f"    {r.icao24} t={r.time:.0f} {LABELS[r.label]}: {rec.loc[idx, 'reason'][:160]}")
    before, after = caught_events(base), caught_events(rec)
    lost = sorted(set(before) - set(after))
    print(f"ATTACK EVENTS LOST: {len(lost)}")
    for e in lost:
        print(f"    {e} ({LABELS[before[e]]})")
    legit_att = base[(base.label == 0) & base.icao24.isin(set(base[base.label > 0].icao24))]
    cleared = (was & ~now).loc[legit_att.index]
    print(f"legit rows on attacked aircraft flagged: {was.loc[legit_att.index].sum()} -> "
          f"{now.loc[legit_att.index].sum()} (cleared {cleared.sum()})")
    other = base[(base.label == 0) & ~base.index.isin(legit_att.index)]
    print(f"legit rows on other aircraft flagged: {was.loc[other.index].sum()} -> {now.loc[other.index].sum()}")
    status = pd.Series([e["status"] for e in episodes]).value_counts().to_dict()
    print(f"episodes: {status}")
    return rec


def per_event(res):
    out = []
    for label in (1, 2, 3):
        ev = attack_events(res, label)
        flagged = ev.assign(**{c: ev[COL.get(c, c)] == "suspicious" for c in CHECKS + ["combined"]})
        caught = flagged.groupby("event")[CHECKS + ["combined"]].any()
        first = flagged[flagged.combined].groupby("event").time.min()
        delay = first - ev.groupby("event").time.min()
        out.append({"attack": LABELS[label], "events": len(caught),
                    **{c: int(caught[c].sum()) for c in CHECKS},
                    "combined": int(caught.combined.sum()),
                    "rate": f"{caught.combined.mean():.0%}",
                    "delay med s": round(delay.median()), "delay max s": round(delay.max())})
    return pd.DataFrame(out)


def main():
    df = load_mendeley()
    legit = df[df.label == 0]
    half_a, half_b = split_ids(legit.icao24)
    sim, sim_name = load_latest_sim()
    routes = load_routes(load_sim_routes(sim_name).to_dict("records"))
    network = load_sim_table(sim_name, "network").to_dict("records")
    sim_a, sim_b = split_ids(sim.icao24)

    print("=" * 70 + "\nSTEP 1: false alarms (held-out halves)\n" + "=" * 70)
    for gate, cfg in GATE.items():
        print(f"near-ground gate {gate}:")
        false_alarms(run(legit[legit.icao24.isin(half_b)], "time", rss_config=cfg),
                     f"legit half B ({len(half_b)} aircraft)", "time")
        false_alarms(run(legit[legit.icao24.isin(half_a)], "time", rss_config=cfg),
                     f"legit half A ({len(half_a)} aircraft, reference)", "time")
    print(f"drones ({sim_name}, with rss and the network feed):")
    false_alarms(run(sim[sim.icao24.isin(sim_b)], "time_position", routes=routes, network=network),
                 f"sim half B ({len(sim_b)} drones)", "time_position")
    if "--honest-only" in sys.argv:
        return

    for gate, cfg in GATE.items():
        print("\n" + "=" * 70 + f"\nSTEP 2+3: attacks, full stream, gate {gate}\n" + "=" * 70)
        res = recovery_effect(df, cfg)
        print("\nper event, recovery on:")
        print(per_event(res).to_string(index=False))
        fl = res[(res.label == 0) & (res.combined == "suspicious")]
        attacked = set(res[res.label > 0].icao24)
        on_att = fl.icao24.isin(attacked)
        print(f"legit rows flagged in the mixed stream: {len(fl)} "
              f"({on_att.sum()} on attacked aircraft, {(~on_att).sum()} on others)")
        print("legit labels in the mixed stream: "
              f"{res[res.label == 0].combined.value_counts().to_dict()}")


if __name__ == "__main__":
    main()
