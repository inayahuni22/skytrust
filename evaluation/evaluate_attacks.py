"""
Drone attack evaluation (Week 3), against the pre-registered predictions in NOTES.md.
Thresholds are frozen (NOTES.md, commit 56947df); nothing here is tuned.

For each attack run in data/sim/attacks/ (seeds >= 1000):
  1. All 8 checks + combiner over the reports in ARRIVAL order (recovery off).
  2. Per event: caught (combined SUSPICIOUS on any message of the victim ID
     arriving in [start, end + 1 s]), delay, which checks caught it, variant.
  3. False alarms: clean drones (all messages), attacked drones before their
     event. After-end flags on attacked drones reported separately.
  4. Pre-registered recovery test: same stream with recovery + "seen off the
     track first" rule; metrics (1) attack rows wrongly cleared, (2) attack
     events lost, (3) real-track rows cleared, every case listed.
Ground truth (truth.csv, events.csv) is joined only after the checks have run.

Usage (from the project root):
    python evaluation/evaluate_attacks.py --seeds 1101,1102,1103            # pre-registered headline
    python evaluation/evaluate_attacks.py --seeds 1201,1202,1203 --tag posthoc \
        --no-recovery --compare-without-fix                                  # post-hoc fix runs

Two "caught" counts per event: the pre-registered one (any message of the ID in
[start, end + 1 s]) and the STRICT one (a falsified/injected message flagged),
which doesn't count the honest return report that can land in the extra second.
"""

import argparse
import json

import pandas as pd

from common import ATTACK_DIR
from skytrust.checks.route import load_routes
from skytrust.checks import timestamp as timestamp_check
from skytrust.combiner import Combiner

CHECKS = ["movement", "dynamics", "kinematics", "rss", "route", "network", "timestamp", "duplicate_id"]
TYPES = ["jump", "drift", "position_only", "clone", "replay", "gps_spoof", "replay_sametime"]
pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)


def variant(kind, p):
    """Variant bins fixed in the pre-registration."""
    if kind == "jump":
        o = p["offset_m"]
        return "<190 m" if o < 190 else ("190-400 m" if o < 400 else ">=400 m")
    if kind in ("drift", "position_only"):
        return "final <250 m" if final_offset(kind, p) < 250 else "final >=250 m"
    if kind == "clone":
        return "<500 m" if p["shift_m"] < 500 else ">=500 m"
    if kind == "replay":
        return "re-stamped" if p["restamp"] else "old timestamps"
    if kind == "replay_sametime":
        return "live timestamp"
    if kind == "gps_spoof":
        d = final_offset(kind, p)
        return "drag <200 m" if d < 200 else ("200-250 m" if d < 250 else ">=250 m")


def final_offset(kind, p, dur=None):
    dur = p["_dur"] if dur is None else dur
    if kind in ("drift", "position_only"):
        return min(p["rate_ms"] * dur, p["max_offset_m"])
    if kind == "gps_spoof":
        return p["rate_ms"] * dur
    return p.get("offset_m", p.get("shift_m"))


def run_stream(reports, routes, network, **kw):
    comb = Combiner(routes=routes, network=network, **kw)
    rows = []
    for rep in reports.to_dict("records"):
        d = comb.process(rep)
        rows.append({"combined": d.label.value, "reason": "; ".join(d.reasons),
                     "discounted": ",".join(d.discounted),
                     **{f"v_{c}": d.results[c].verdict.value for c in CHECKS}})
    return reports.join(pd.DataFrame(rows, index=reports.index)), comb


def load_run(path):
    reports = pd.read_csv(path / "reports.csv").sort_values("time", kind="stable").reset_index(drop=True)
    routes = load_routes(pd.read_csv(path / "routes.csv").to_dict("records"))
    network = pd.read_csv(path / "network.csv").to_dict("records")
    truth = pd.read_csv(path / "truth.csv")[["msg_id", "attack_id", "injected"]]
    events = pd.read_csv(path / "events.csv")
    events["params"] = events.params.map(json.loads)
    return reports, routes, network, truth, events


def per_event(res, events, run):
    out = []
    for e in events.itertuples():
        p = dict(e.params, _dur=e.end - e.start)
        w = res[(res.icao24 == e.icao24) & (res.time >= e.start) & (res.time <= e.end + 1)]
        sus = w[w.combined == "suspicious"]
        inj = w[w.injected == True]  # noqa: E712
        sus_inj = inj[inj.combined == "suspicious"]
        after = res[(res.icao24 == e.icao24) & (res.time > e.end + 1)]
        out.append({
            "run": run, "attack_id": e.attack_id, "type": e.type, "drone": e.icao24,
            "variant": variant(e.type, p), "duration_s": round(e.end - e.start),
            "size_m": round(final_offset(e.type, p)) if not e.type.startswith("replay") else None,
            "delay_param": p.get("delay_s"),
            "caught": len(sus) > 0,
            "delay_s": round(sus.time.min() - e.start, 1) if len(sus) else None,
            "caught_strict": len(sus_inj) > 0,
            "delay_strict_s": round(sus_inj.time.min() - e.start, 1) if len(sus_inj) else None,
            **{c: bool((w[f"v_{c}"] == "suspicious").any()) for c in CHECKS},
            **{f"strict_{c}": bool((inj[f"v_{c}"] == "suspicious").any()) for c in CHECKS},
            "after_end_flag_rows": int((after.combined == "suspicious").sum()),
            "after_end_checks": ",".join(c for c in CHECKS if (after[f"v_{c}"] == "suspicious").any()),
        })
    return pd.DataFrame(out)


def false_alarms(res, events):
    attacked = dict(zip(events.icao24, events.start))
    clean = res[~res.icao24.isin(attacked)]
    before = res[res.icao24.isin(attacked) & (res.time < res.icao24.map(attacked))]
    return clean, before


def stretches(d):
    s = d.sort_values(["icao24", "time"])
    sus = s.combined == "suspicious"
    return int((sus & ~sus.groupby(s.icao24).shift(fill_value=False)).sum())


def recovery_test(base, rec, ev_base):
    """Pre-registered metrics (1)-(3), every case listed."""
    was, now = base.combined == "suspicious", rec.combined == "suspicious"
    attack_rows = base.injected == True  # noqa: E712
    wrong = base[attack_rows & was & ~now]
    # (2) events lost: caught without recovery, missed with it
    lost = []
    for e in ev_base[ev_base.caught].itertuples():
        w = rec[(rec.icao24 == e.drone) & (rec.time >= e.start) & (rec.time <= e.end + 1)]
        if not (w.combined == "suspicious").any():
            lost.append(e.attack_id)
    attacked = set(ev_base.drone)
    real = base[~attack_rows & base.icao24.isin(attacked)]
    cleared_real = real[was.loc[real.index] & ~now.loc[real.index]]
    return wrong, lost, cleared_real, real[was.loc[real.index]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", required=True, help="comma-separated attack seeds to evaluate")
    ap.add_argument("--tag", default="", help="suffix for output files")
    ap.add_argument("--no-recovery", action="store_true")
    ap.add_argument("--compare-without-fix", action="store_true",
                    help="also run with the post-hoc same-timestamp rule switched off")
    args = ap.parse_args()
    seeds = {f"_s{s}" for s in args.seeds.split(",")}
    tag = f"_{args.tag}" if args.tag else ""
    runs = sorted(p for p in ATTACK_DIR.glob("*_s*")
                  if (p / "events.csv").exists() and any(p.name.endswith(s) for s in seeds))
    all_ev, fa_rows, rec_out, nofix = [], [], [], []
    for path in runs:
        reports, routes, network, truth, events = load_run(path)
        print(f"{path.name}: {len(reports)} reports, {reports.icao24.nunique()} drones, {len(events)} events")
        res, _ = run_stream(reports, routes, network)
        res = res.merge(truth, on="msg_id", how="left")
        events = events.assign(start=events.start, end=events.end)
        ev = per_event(res, events, path.name)
        ev = ev.merge(events[["attack_id", "start", "end"]], on="attack_id")
        all_ev.append(ev)
        clean, before = false_alarms(res, events)
        fa_rows.append({"run": path.name, "clean drones": clean.icao24.nunique(), "clean rows": len(clean),
                        "clean suspicious rows": int((clean.combined == "suspicious").sum()),
                        "clean stretches": stretches(clean),
                        "before-start suspicious rows": int((before.combined == "suspicious").sum())})
        for c in CHECKS:
            fa_rows[-1][f"fa_{c}"] = int((clean[f"v_{c}"] == "suspicious").sum() + (before[f"v_{c}"] == "suspicious").sum())
        fl = pd.concat([clean, before])
        fl = fl[fl.combined == "suspicious"]
        for _, r in fl.head(10).iterrows():
            print(f"   FALSE ALARM {r.icao24} t={r.time:.0f}: {r.reason[:200]}")

        if args.compare_without_fix:
            timestamp_check.SAME_TIME_CONFLICT = False
            off, _ = run_stream(reports, routes, network)
            timestamp_check.SAME_TIME_CONFLICT = True
            off = off.merge(truth, on="msg_id", how="left")
            ev_off = per_event(off, events, path.name)
            nofix.append(ev_off.assign(fa_clean_rows=int((off[~off.icao24.isin(set(events.icao24))].combined
                                                          == "suspicious").sum())))
        if not args.no_recovery:
            rec, comb = run_stream(reports, routes, network, recovery=True, departure_rule=True)
            rec = rec.merge(truth, on="msg_id", how="left")
            wrong, lost, cleared, real_flagged = recovery_test(res, rec, ev)
            rec_out.append((path.name, wrong, lost, cleared, real_flagged, comb.episodes, rec))
        res.to_csv(path / f"eval_rows{tag}.csv", index=False)

    ev = pd.concat(all_ev, ignore_index=True)
    ev.to_csv(ATTACK_DIR / f"eval_events{tag}.csv", index=False)

    print("\n" + "=" * 90 + "\nPER TYPE (combined + per check, events caught)\n" + "=" * 90)
    rows = []
    for t in TYPES:
        d = ev[ev.type == t]
        if not len(d):
            continue
        rows.append({"type": t, "events": len(d), "caught (pre-reg)": int(d.caught.sum()),
                     "caught STRICT": int(d.caught_strict.sum()),
                     **{f"s_{c}": int(d[f"strict_{c}"].sum()) for c in CHECKS},
                     "delay med (strict)": d.delay_strict_s.median(), "delay max (strict)": d.delay_strict_s.max()})
    print(pd.DataFrame(rows).to_string(index=False))
    print("\n(pre-registered window, per check, for reference)")
    rows = []
    for t in TYPES:
        d = ev[ev.type == t]
        if not len(d):
            continue
        rows.append({"type": t, "events": len(d), "caught": int(d.caught.sum()),
                     **{c: int(d[c].sum()) for c in CHECKS},
                     "delay med": d.delay_s.median(), "delay max": d.delay_s.max(),
                     "after-end flagged events": int((d.after_end_flag_rows > 0).sum())})
    print(pd.DataFrame(rows).to_string(index=False))

    print("\nPER VARIANT")
    v = ev.groupby(["type", "variant"]).agg(events=("caught", "size"), caught=("caught", "sum"),
                                            caught_strict=("caught_strict", "sum"),
                                            delay_med=("delay_s", "median"))
    print(v.to_string())

    print("\nEVERY MISSED EVENT (strict)")
    cols = ["run", "attack_id", "type", "drone", "variant", "duration_s", "size_m", "delay_param", "caught"]
    print(ev[~ev.caught_strict][cols].to_string(index=False))

    if nofix:
        off = pd.concat(nofix, ignore_index=True)
        print("\nEFFECT OF THE POST-HOC RULE (same streams, rule off vs on, strict)")
        cmp = pd.DataFrame({"off": off.groupby("type").caught_strict.sum(),
                            "on": ev.groupby("type").caught_strict.sum(),
                            "events": ev.groupby("type").size()})
        print(cmp.to_string())
        changed = ev.merge(off, on=["run", "attack_id"], suffixes=("", "_off"))
        changed = changed[changed.caught_strict != changed.caught_strict_off]
        print("events whose outcome changed: " + ", ".join(f"{r.run[-5:]} {r.attack_id} {r.type}"
                                                           for r in changed.itertuples()))
        print(f"clean-drone suspicious rows with the rule off: {off.groupby("run").fa_clean_rows.first().sum()}")

    print("\nFALSE ALARMS")
    print(pd.DataFrame(fa_rows).T.to_string())

    if args.no_recovery:
        return
    print("\n" + "=" * 90 + "\nPRE-REGISTERED RECOVERY TEST (drones, seen-off rule)\n" + "=" * 90)
    tot_wrong = sum(len(w) for _, w, *_ in rec_out)
    tot_lost = sum(len(l) for _, _, l, *_ in rec_out)
    tot_cleared = sum(len(c) for _, _, _, c, *_ in rec_out)
    tot_real = sum(len(r) for *_, r, _, _ in rec_out)
    print(f"(1) attack rows wrongly cleared: {tot_wrong}")
    print(f"(2) attack events lost: {tot_lost}")
    print(f"(3) real-track rows cleared: {tot_cleared} of {tot_real} real-track rows flagged without recovery")
    for name, wrong, lost, cleared, _, episodes, rec in rec_out:
        st = pd.Series([e["status"] for e in episodes]).value_counts().to_dict()
        print(f"  {name}: episodes {st}")
        ids = ev[ev.run == name].set_index("drone")
        for idx, r in wrong.iterrows():
            e = ids.loc[r.icao24]
            print(f"    WRONGLY CLEARED {r.icao24} t={r.time:.0f} ({e.type} {e.attack_id}, {e.variant}, "
                  f"{r.time - e.start:.0f} s in): {rec.loc[idx, 'reason'][:170]}")
        for a in lost:
            print(f"    EVENT LOST {a}")
        if len(cleared):
            g = cleared.groupby("icao24").size()
            print("    real-track rows cleared per drone: " + ", ".join(
                f"{k} ({ids.loc[k].type}) {n}" for k, n in g.items()))
    decision = "ON for drones" if tot_wrong == 0 and tot_lost == 0 and tot_cleared > 0 else "OFF"
    print(f"DECISION (pre-registered rule): recovery {decision}")


if __name__ == "__main__":
    main()
