"""
Export the static data the dashboard reads (Week 4).

    python scripts/export_dashboard.py results   -> dashboard/public/data/results.json

results.json is the evaluation for the Results page. Every number that the
evaluation CSVs hold is COMPUTED from them here (data/sim/attacks/):
  eval_events_strict.csv    headline per event, strict count (seeds 1101-1103)
  eval_events.csv           same events: pre-registered count, size, duration
  eval_events_posthoc.csv   post-hoc runs (seeds 1201-1203, same-timestamp rule on)
  <run>/eval_rows*.csv      every message's combined label (false alarms)
A few numbers exist only in NOTES.md (predictions, the Mendeley aircraft runs,
the recovery test, the post-hoc rule-off counts). Those are typed in below, each
with the NOTES.md section it comes from, and marked "source" in the JSON.
Nothing is re-run or tuned: this only reads finished results.
"""

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from skytrust.serialize import CHECKS, SCHEMA  # noqa: E402

ATTACK_DIR = ROOT / "data" / "sim" / "attacks"
OUT_DIR = ROOT / "dashboard" / "public" / "data"
HEADLINE_SEEDS = ("1101", "1102", "1103")
POSTHOC_SEEDS = ("1201", "1202", "1203")
HEADLINE_TYPES = ["jump", "drift", "position_only", "clone", "replay", "gps_spoof"]
TYPE_NAMES = {
    "jump": "Position jump", "drift": "Slow drift, velocity faked to match",
    "position_only": "Slow drift, position only", "clone": "Cloned ID (second transmitter)",
    "replay": "Replay (old or re-stamped)", "gps_spoof": "In-flight GPS spoof",
    "replay_sametime": "Replay with a live timestamp",
}

# --- typed in from NOTES.md ---------------------------------------------------------

NOTES_PREDICTIONS = "NOTES.md: PRE-REGISTERED PREDICTIONS: drone attack evaluation"
PREDICTED = {   # combined caught range (of 24) and median delay, as pre-registered
    "jump": {"caught": [23, 24], "delay": "0 s"},
    "drift": {"caught": [18, 23], "delay": "20-90 s"},
    "position_only": {"caught": [18, 23], "delay": "20-90 s"},
    "clone": {"caught": [24, 24], "delay": "0-1 s"},
    "replay": {"caught": [24, 24], "delay": "<= 3 s"},
    "gps_spoof": {"caught": [5, 11], "delay": "100-250 s"},
}

NOTES_MISSES = "NOTES.md: RESULTS: drone attack evaluation vs predictions / Every missed event (strict)"
MISS_WHY = {    # (seed, attack_id) -> why it was missed; gps_spoof misses share one reason
    ("1101", "A012"): "under the network tolerance, offset along the route",
    ("1101", "A016"): "under every tolerance",
    ("1102", "A021"): "under every tolerance",
    ("1103", "A021"): "under every tolerance",
    ("1103", "A024"): "under the network tolerance, offset along the route",
    ("1102", "A034"): "every copy carried exactly a live message's timestamp, so every check "
                      "took it for a re-send (fixed post-hoc: same-timestamp rule)",
}
GPS_SPOOF_WHY = ("drag under the network tolerance (190 m); the reports stay on route and "
                 "self-consistent, so no other check can see it")

NOTES_POSTHOC = "NOTES.md: POST-HOC: same-timestamp rule in the timestamp check"
POSTHOC_RULE_OFF = {"replay_sametime": 10, "other_types": 126}   # same streams, rule off (strict)

RECOVERY_TEST = {
    "source": "NOTES.md: RESULTS: drone attack evaluation vs predictions / Pre-registered recovery test",
    "rows": [
        {"metric": "attack rows wrongly cleared", "predicted": "0-2", "result": "29", "held": False},
        {"metric": "attack events lost", "predicted": "0", "result": "0", "held": True},
        {"metric": "real-track rows cleared", "predicted": "> 0", "result": "320 of 7,727", "held": True},
        {"metric": "decision", "predicted": "OFF (~60%)", "result": "OFF", "held": True},
    ],
    "summary": "Recovery (deciding which side is real after an attack) stays off: every "
               "wrongly cleared row came from 5 small jump events that route and network "
               "did not flag. A departure then a return is not enough evidence when the "
               "departure is the attack itself.",
}

AIRCRAFT = {
    "source": "NOTES.md: Verdict combiner, basic (Mendeley ADS-B injection dataset)",
    "note": "First five checks only (movement, dynamics, kinematics, rss, route); timestamp and "
            "duplicate-ID never ran on the dataset's attack rows. Route is 0 because the "
            "dataset has no filed routes.",
    "attacks": [
        {"type": "path modification", "events": 60, "caught": 16, "caught_realistic": 15,
         "note": "the 16th is a doubtful low-and-close rss catch that disappears with the "
                 "post-hoc near-ground gate; read it as 15/60"},
        {"type": "velocity drift", "events": 117, "caught": 82},
        {"type": "ghost aircraft", "events": 22, "caught": 22,
         "note": "inflated: the dataset's ghosts jump ~10 km per report"},
    ],
    "false_alarms": {"aircraft": 4, "of_aircraft": 127, "rows": 26, "split": "legit half B (held out)",
                     "note": "all rss, on low and slow aircraft close to the receiver, where the "
                             "free-space signal model breaks"},
}

# --- loading ----------------------------------------------------------------------------


def seed_of(run):
    return run.rsplit("_s", 1)[1]


def load_headline_events():
    """Headline events: strict outcome joined with the pre-registered columns."""
    pre = pd.read_csv(ATTACK_DIR / "eval_events.csv")
    strict = pd.read_csv(ATTACK_DIR / "eval_events_strict.csv")
    strict = strict.rename(columns={"caught_on_injected": "caught_strict", "delay_inj": "delay_strict_s",
                                    **{c: f"strict_{c}" for c in CHECKS}})
    ev = pre.merge(strict.drop(columns=["type", "variant", "caught"]), on=["run", "attack_id"], validate="1:1")
    assert len(ev) == 144, len(ev)
    return ev[ev.run.map(seed_of).isin(HEADLINE_SEEDS)]


def load_posthoc_events():
    ev = pd.read_csv(ATTACK_DIR / "eval_events_posthoc.csv")
    return ev[ev.run.map(seed_of).isin(POSTHOC_SEEDS)]


def run_dirs(seeds):
    return sorted(p for p in ATTACK_DIR.glob("*_s*") if p.is_dir() and seed_of(p.name) in seeds)


# --- results ------------------------------------------------------------------------


def _r(x, digits=1):
    return None if pd.isna(x) else round(float(x), digits)


def type_rows(ev, types):
    rows = []
    for t in types:
        d = ev[ev.type == t]
        if not len(d):
            continue
        caught = d[d.caught_strict]
        rows.append({
            "type": t, "name": TYPE_NAMES[t], "events": len(d),
            "caught": int(d.caught_strict.sum()),
            "caught_preregistered": int(d.caught.sum()),
            "delay_median_s": _r(caught.delay_strict_s.median()),
            "delay_max_s": _r(caught.delay_strict_s.max()),
            "per_check": {c: int(d[f"strict_{c}"].sum()) for c in CHECKS},
        })
    return rows


def event_rows(ev):
    """Every event, for the delay chart and the misses table."""
    out = []
    for e in ev.sort_values(["type", "run", "attack_id"]).itertuples():
        out.append({"run": e.run, "seed": int(seed_of(e.run)), "attack_id": e.attack_id, "type": e.type,
                    "variant": e.variant, "size_m": _r(e.size_m, 0), "duration_s": int(e.duration_s),
                    "caught": bool(e.caught_strict), "delay_s": _r(e.delay_strict_s),
                    "checks": [c for c in CHECKS if getattr(e, f"strict_{c}")]})
    return out


def miss_why(seed, attack_id, kind):
    if kind == "gps_spoof":
        return GPS_SPOOF_WHY
    return MISS_WHY.get((seed, attack_id))


def misses(ev):
    out = []
    for row in event_rows(ev):
        if row["caught"]:
            continue
        why = miss_why(str(row["seed"]), row["attack_id"], row["type"])
        if why is None:
            raise SystemExit(f"no 'why' for missed event {row['run']} {row['attack_id']}: add it to MISS_WHY")
        out.append({**{k: row[k] for k in ("run", "seed", "attack_id", "type", "variant", "size_m",
                                           "duration_s")}, "why": why})
    return out


def false_alarms(seeds, rows_file):
    """Suspicious rows on honest messages: clean drones, and attacked drones before their attack.
    (After-end flags on the real drone are not false alarms; they are reported per event.)"""
    honest, clean, cases = 0, 0, []
    for path in run_dirs(seeds):
        r = pd.read_csv(path / rows_file, usecols=["icao24", "time", "combined", "reason"])
        start = dict(pd.read_csv(path / "events.csv")[["icao24", "start"]].values)
        is_clean = ~r.icao24.isin(start)
        before = r.icao24.isin(start) & (r.time < r.icao24.map(start))
        h = r[is_clean | before]
        honest += len(h)
        clean += int(is_clean.sum())
        for x in h[h.combined == "suspicious"].itertuples():
            cases.append({"run": path.name, "id": x.icao24, "clean_drone": bool(is_clean[x.Index]),
                          "seconds_before_attack": None if is_clean[x.Index] else round(start[x.icao24] - x.time),
                          "reason": x.reason})
    return {"honest_messages": honest, "clean_drone_messages": clean, "suspicious": len(cases), "cases": cases}


def build_results():
    head, post = load_headline_events(), load_posthoc_events()
    head_types = type_rows(head, HEADLINE_TYPES)
    for row in head_types:
        row["predicted"] = PREDICTED[row["type"]]
        lo, hi = row["predicted"]["caught"]
        row["prediction_held"] = lo <= row["caught"] <= hi
    post_types = type_rows(post, HEADLINE_TYPES + ["replay_sametime"])
    other = sum(r["caught"] for r in post_types if r["type"] != "replay_sametime")
    for row in post_types:
        if row["type"] == "replay_sametime":
            row["caught_rule_off"] = POSTHOC_RULE_OFF["replay_sametime"]

    return {
        "schema": SCHEMA,
        "provenance": {
            "headline_seeds": [int(s) for s in HEADLINE_SEEDS],
            "posthoc_seeds": [int(s) for s in POSTHOC_SEEDS],
            "thresholds_frozen": "35b1c6e",
            "predictions_committed": "d2630f3",
            "caught_definition": "an event is caught when a falsified or injected message is labelled "
                                 "Suspicious (strict count). The pre-registered count also accepted the "
                                 "real drone's first report after the attack; both are given.",
            "checks": CHECKS,
        },
        "headline": {
            "source_predictions": NOTES_PREDICTIONS,
            "types": head_types,
            "events": event_rows(head),
            "false_alarms": false_alarms(HEADLINE_SEEDS, "eval_rows.csv"),
        },
        "misses": {"source_why": NOTES_MISSES, "events": misses(head)},
        "posthoc": {
            "source": NOTES_POSTHOC,
            "what": "Same-timestamp rule in the timestamp check, added after the headline results "
                    "(which stay as they were). Tested on fresh seeds; the replay_sametime attack "
                    "type was added to test it.",
            "rule_off": {"replay_sametime": POSTHOC_RULE_OFF["replay_sametime"],
                         "other_types": POSTHOC_RULE_OFF["other_types"]},
            "rule_on_other_types": other,
            "types": post_types,
            "events": event_rows(post),
            "false_alarms": false_alarms(POSTHOC_SEEDS, "eval_rows_posthoc.csv"),
        },
        "recovery_test": RECOVERY_TEST,
        "aircraft": AIRCRAFT,
    }


def write_json(obj, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
    path.write_text(text, encoding="utf-8")
    print(f"wrote {path.relative_to(ROOT)} ({len(text) / 1024:.0f} KB)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["results"])
    args = ap.parse_args()
    if args.what == "results":
        res = build_results()
        write_json(res, OUT_DIR / "results.json")
        for t in res["headline"]["types"]:
            print(f"  {t['type']:<14} {t['caught']}/{t['events']}  median {t['delay_median_s']} s")
        fa = res["headline"]["false_alarms"]
        print(f"  false alarms {fa['suspicious']} of {fa['honest_messages']:,}; misses {len(res['misses']['events'])}")


if __name__ == "__main__":
    main()
