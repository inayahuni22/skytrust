"""
Export the static data the dashboard reads (Week 4).

    python scripts/export_dashboard.py results   -> dashboard/public/data/results.json
    python scripts/export_dashboard.py replays   -> dashboard/public/data/replays/*.json, map.json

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

Replays are short excerpts of the attack runs for the map and the Attack lab.
Which events become replays is a FIXED RULE, so nothing is cherry-picked:
  - per headline type (seeds 1101-1103): the strictly caught event whose delay is
    closest to that type's median delay (ties: run, then attack id);
  - replay_sametime: the same rule on the post-hoc seeds 1201-1203 (marked post-hoc);
  - gps_spoof_missed, position_only_missed: the missed event with the LARGEST
    drag / offset (the nearest miss, the most informative one);
  - clean: the first 10 never-attacked drones of seed 1101, 600 s from 900 s in.
How a replay is made:
  1. ALL checks + combiner run over the WHOLE run in arrival order (the checks keep
     state, so running them on an excerpt would give different verdicts);
  2. the excerpt is cut afterwards: attack start - 90 s to attack end + 90 s, the
     victim plus the 9 never-attacked drones nearest to it;
  3. ground truth is attached only then (truth.csv), as a "truth" tag;
  4. the excerpt's outcome (caught or not, delay) must equal the evaluation CSV,
     or the export stops: the replay shows exactly what was measured.
The code that runs is today's (same-timestamp rule on). For the headline events
chosen here that rule changes nothing; step 4 would catch it if it did.
"""

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from skytrust.checks.network import TOLERANCE_M as NETWORK_TOLERANCE_M  # noqa: E402
from skytrust.checks.route import load_routes  # noqa: E402
from skytrust.combiner import DISPLAY, Combiner  # noqa: E402
from skytrust.serialize import (  # noqa: E402
    CHECKS, EXPORT_DIR, SCHEMA, alert_episodes, flagged_checks, report_entry)
from skytrust.sim.drones import AIRPORTS, NO_FLY_RADIUS_M  # noqa: E402
from skytrust.sim.radio import RANGE_M, RECEIVERS  # noqa: E402

ATTACK_DIR = ROOT / "data" / "sim" / "attacks"
OUT_DIR = EXPORT_DIR    # dashboard/public/data (the API reads the same folder)
HEADLINE_SEEDS = ("1101", "1102", "1103")
POSTHOC_SEEDS = ("1201", "1202", "1203")
HEADLINE_TYPES = ["jump", "drift", "position_only", "clone", "replay", "gps_spoof"]
TYPE_NAMES = {
    "jump": "Position jump", "drift": "Slow drift, velocity faked to match",
    "position_only": "Slow drift, position only", "clone": "Cloned ID (second transmitter)",
    "replay": "Replay (old or re-stamped)", "gps_spoof": "In-flight GPS spoof",
    "replay_sametime": "Replay with a live timestamp",
}

# The tolerance an attack's size (offset or drag, in metres) is compared with on the
# Results page. The value is the check's own frozen constant, never typed in here.
# clone / replay: no size tolerance applies (they are caught by ID and time, not offset).
NETWORK_TOLERANCE = {"check": "network", "m": NETWORK_TOLERANCE_M}
SIZE_TOLERANCE = {
    "jump": NETWORK_TOLERANCE, "drift": NETWORK_TOLERANCE, "position_only": NETWORK_TOLERANCE,
    "gps_spoof": NETWORK_TOLERANCE, "clone": None, "replay": None, "replay_sametime": None,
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
            "tolerance": SIZE_TOLERANCE[t],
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
            "thresholds_frozen": "56947df",
            "predictions_committed": "9145ac3",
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


# --- replays ---------------------------------------------------------------------------

MARGIN_S = 90.0               # replay window: attack start - 90 s to attack end + 90 s
N_BACKGROUND = 9              # never-attacked drones shown around the victim
CLEAN = {"seed": "1101", "drones": 10, "from_s": 900.0, "duration_s": 600.0}
MAX_FILE_BYTES = 1_000_000    # keep the static site light
REPLAY_ORDER = ["clean", "jump", "drift", "position_only", "position_only_missed", "clone", "replay",
                "replay_sametime", "gps_spoof", "gps_spoof_missed"]
SUMMARIES = {
    "clean": "Ten drones flying their filed routes, no attack. Nothing should be flagged.",
    "jump": "A rogue operator shifts its own reported position by a fixed offset; the velocity "
            "stays honest.",
    "drift": "A rogue operator lets its reported position drift away slowly and fakes the velocity "
             "to match, so the track stays self-consistent.",
    "position_only": "A rogue operator lets its reported position drift away slowly; the velocity "
                     "is left honest.",
    "clone": "A ground transmitter sends the victim's ID with a shifted copy of its track, "
             "alongside the real drone.",
    "replay": "A ground transmitter re-broadcasts the victim's own messages from minutes earlier, "
              "alongside the real drone.",
    "replay_sametime": "A ground transmitter re-broadcasts earlier messages, each stamped with the "
                       "exact timestamp of the live message it follows.",
    "gps_spoof": "A spoofer drags the drone's GPS fix slowly. The autopilot follows the fake fix, so "
                 "the real drone leaves its route while its reports stay on it; only independent "
                 "evidence (the network position) can see it.",
}


def replay_title(kind, p, size, missed):
    t = {"jump": f"Position jump, {p.get('offset_m', 0):.0f} m",
         "drift": f"Slow drift, velocity faked, {size:.0f} m",
         "position_only": f"Slow drift, position only, {size:.0f} m",
         "clone": f"Cloned ID, shifted {p.get('shift_m', 0):.0f} m",
         "replay": f"Replay, {p.get('delay_s', 0):.0f} s old, "
                   + ("re-stamped" if p.get("restamp") else "old timestamps"),
         "replay_sametime": f"Replay with live timestamps, {p.get('delay_s', 0):.0f} s old",
         "gps_spoof": f"GPS spoof, dragged {size:.0f} m"}[kind]
    return t + (" (missed)" if missed else "")


def _closest_to_median(d):
    """The strictly caught event whose delay is closest to the median (ties: run, attack id)."""
    caught = d[d.caught_strict]
    dist = (caught.delay_strict_s - caught.delay_strict_s.median()).abs()
    return caught.assign(_dist=dist).sort_values(["_dist", "run", "attack_id"]).iloc[0]


def _largest_miss(d):
    missed = d[~d.caught_strict]
    return missed.sort_values(["size_m", "run", "attack_id"], ascending=[False, True, True]).iloc[0]


def pick_events():
    """{replay id: (event row, posthoc)} by the fixed rule in the module docstring."""
    head, post = load_headline_events(), load_posthoc_events()
    picks = {t: (_closest_to_median(head[head.type == t]), False) for t in HEADLINE_TYPES}
    picks["replay_sametime"] = (_closest_to_median(post[post.type == "replay_sametime"]), True)
    for t in ("gps_spoof", "position_only"):
        picks[f"{t}_missed"] = (_largest_miss(head[head.type == t]), False)
    return picks


def nearest_clean(reports, clean_ids, victim, window, n):
    """The n never-attacked drones whose mean position in the window is nearest the victim's."""
    w = reports[(reports.time >= window[0]) & (reports.time <= window[1])]
    centre = w[w.icao24 == victim][["latitude", "longitude"]].mean()
    m = w[w.icao24.isin(clean_ids)].groupby("icao24")[["latitude", "longitude"]].mean()
    d2 = (m.latitude - centre.latitude) ** 2 + ((m.longitude - centre.longitude) * 0.906) ** 2  # cos 25 deg
    return list(d2.sort_values().index[:n])


def process_run(path, specs):
    """Run every check over the whole run, keep the report entries each replay needs."""
    reports = pd.read_csv(path / "reports.csv").sort_values("time", kind="stable").reset_index(drop=True)
    route_rows = pd.read_csv(path / "routes.csv")
    network = pd.read_csv(path / "network.csv").to_dict("records")
    truth = pd.read_csv(path / "truth.csv", usecols=["msg_id", "injected"])
    injected = set(truth.msg_id[truth.injected.astype(str) == "True"])
    events = pd.read_csv(path / "events.csv")
    clean_ids = sorted(set(reports.icao24) - set(events.icao24))

    for s in specs:
        if s["victim"] is None:            # the clean replay
            t_min = reports.time.min()
            s["window"] = (t_min + CLEAN["from_s"], t_min + CLEAN["from_s"] + CLEAN["duration_s"])
            s["ids"] = clean_ids[:CLEAN["drones"]]
        else:
            s["ids"] = [s["victim"]] + nearest_clean(reports, clean_ids, s["victim"], s["window"], N_BACKGROUND)
        s["entries"], s["routes_seen"], s["callsigns"] = [], {i: set() for i in s["ids"]}, {}
        s["id_set"] = set(s["ids"])

    comb = Combiner(routes=load_routes(route_rows.to_dict("records")), network=network)
    for rep in reports.to_dict("records"):
        decision = comb.process(rep)              # checks see the report only, never the truth
        icao, t = rep["icao24"], rep["time"]
        for s in specs:
            lo, hi = s["window"]
            if icao not in s["id_set"] or not lo <= t <= hi:
                continue
            victim = icao == s["victim"]
            truth_tag = ("injected" if rep["msg_id"] in injected
                         else "after_attack" if victim and t > s["event"].end else "honest")
            s["entries"].append(report_entry(rep, decision, lo, full=victim, truth=truth_tag))
            s["callsigns"][icao] = rep["callsign"]
            if isinstance(rep.get("route_id"), str):
                s["routes_seen"][icao].add(rep["route_id"])
    events["params"] = events.params.map(json.loads)
    params = dict(zip(events.attack_id, events.params))
    return [build_replay(s, route_rows, params) for s in specs]


def route_json(route_rows, route_ids):
    out = {}
    for rid in sorted(route_ids):
        r = route_rows[route_rows.route_id == rid].sort_values("seq")
        out[rid] = {"corridor_m": float(r.corridor_m.iloc[0]),
                    "points": [[round(a, 5), round(b, 5)] for a, b in zip(r.latitude, r.longitude)]}
    return out


def verify_outcome(s, entries, start):
    """The excerpt must show exactly what the evaluation measured (strict count)."""
    e, victim = s["event"], s["victim"]
    inj = [x for x in entries if x["id"] == victim and x["truth"] == "injected"]
    flagged = [x for x in inj if x["label"] == "suspicious"]
    caught = bool(flagged)
    delay = round(flagged[0]["t"] - start, 1) if caught else None
    checks = [c for c in CHECKS if any(c in flagged_checks(x["v"]) for x in inj)]
    want_checks = [c for c in CHECKS if bool(getattr(e, f"strict_{c}"))]
    if caught != bool(e.caught_strict) or checks != want_checks or (
            caught and abs(delay - e.delay_strict_s) > 0.15):
        raise SystemExit(f"{s['id']}: replay disagrees with the evaluation ({e.run} {e.attack_id}): "
                         f"caught {caught} vs {e.caught_strict}, delay {delay} vs {e.delay_strict_s}, "
                         f"checks {checks} vs {want_checks}")
    return caught, delay, checks


def build_replay(s, route_rows, params):
    lo, hi = s["window"]
    entries = s["entries"]
    replay = {"schema": SCHEMA, "id": s["id"], "type": s["type"], "posthoc": s["posthoc"],
              "summary": SUMMARIES[s["type"]],
              "source": {"run": s["run"], "seed": int(seed_of(s["run"])),
                         "rules": "thresholds frozen at 56947df; same-timestamp rule on; recovery off"},
              "t0": round(lo, 1), "duration_s": round(hi - lo, 1), "checks": CHECKS,
              "aircraft": [{"id": i, "callsign": s["callsigns"].get(i), "kind": "drone",
                            "role": "victim" if i == s["victim"] else "background",
                            "routes": sorted(s["routes_seen"][i])} for i in s["ids"]],
              "routes": route_json(route_rows, set().union(*s["routes_seen"].values()))}
    episodes = alert_episodes(entries)

    if s["victim"] is None:
        replay.update(title="Clean traffic, no attack", attack=None, events=[],
                      outcome={"suspicious_reports": sum(x["label"] == "suspicious" for x in entries)})
    else:
        e = s["event"]
        p = params[e.attack_id]
        start, end = round(e.start - lo, 1), round(e.end - lo, 1)
        caught, delay, checks = verify_outcome(s, entries, start)
        after = [x for x in entries if x["truth"] == "after_attack" and x["label"] == "suspicious"]
        events = [{"t": start, "kind": "attack_start"}, {"t": end, "kind": "attack_end"}]
        if caught:
            events.append({"t": round(start + delay, 1), "kind": "first_caught"})
        if after:
            events.append({"t": after[0]["t"], "kind": "first_after_attack_flag"})
        outcome = {"caught": caught, "delay_s": delay, "checks": checks,
                   "after_attack_flags": len(after)}
        if not caught:
            outcome["why"] = miss_why(seed_of(e.run), e.attack_id, e.type)
        replay.update(
            title=replay_title(e.type, p, e.size_m, not caught),
            attack={"attack_id": e.attack_id, "type": e.type, "variant": e.variant, "params": p,
                    "start": start, "end": end, "victim": s["victim"]},
            events=sorted(events, key=lambda x: x["t"]), outcome=outcome)
    replay["reports"] = entries
    replay["episodes"] = episodes
    return replay


def build_replays():
    picks = pick_events()
    specs = [{"id": "clean", "type": "clean", "posthoc": False, "victim": None, "event": None,
              "run": run_dirs((CLEAN["seed"],))[0].name}]
    for rid, (e, posthoc) in picks.items():
        specs.append({"id": rid, "type": e.type, "posthoc": posthoc, "victim": e.drone, "event": e,
                      "run": e.run, "window": (e.start - MARGIN_S, e.end + MARGIN_S)})
    replays = {}
    for run in sorted({s["run"] for s in specs}):
        mine = [s for s in specs if s["run"] == run]
        print(f"{run}: {', '.join(s['id'] for s in mine)}")
        for r in process_run(ATTACK_DIR / run, mine):
            replays[r["id"]] = r
    return [replays[i] for i in REPLAY_ORDER]


def index_entry(r):
    o = r["outcome"]
    return {"id": r["id"], "title": r["title"], "type": r["type"], "posthoc": r["posthoc"],
            "outcome": "clean" if r["attack"] is None else ("caught" if o["caught"] else "missed"),
            "delay_s": o.get("delay_s"), "summary": r["summary"], "file": f"replays/{r['id']}.json",
            "duration_s": r["duration_s"], "drones": len(r["aircraft"]),
            "attack_id": r["attack"]["attack_id"] if r["attack"] else None, "run": r["source"]["run"]}


def build_map():
    return {"schema": SCHEMA,
            "bbox": {"lat": [24.7, 25.5], "lon": [54.8, 55.8]},
            "receivers": [{"id": k, "lat": v[0], "lon": v[1], "range_m": RANGE_M} for k, v in RECEIVERS.items()],
            "no_fly_zones": [{"name": k, "lat": v[0], "lon": v[1], "radius_m": NO_FLY_RADIUS_M}
                             for k, v in AIRPORTS.items()],
            "labels": {k.value: v for k, v in DISPLAY.items()},
            "checks": CHECKS}


def write_json(obj, path, limit=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
    size = len(text.encode("utf-8"))
    if limit and size > limit:
        raise SystemExit(f"{path.name} is {size:,} bytes, over the {limit:,} limit")
    path.write_text(text, encoding="utf-8")
    print(f"wrote {path.relative_to(ROOT)} ({size / 1024:.0f} KB)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["results", "replays"])
    args = ap.parse_args()
    if args.what == "replays":
        replays = build_replays()
        for r in replays:
            write_json(r, OUT_DIR / "replays" / f"{r['id']}.json", MAX_FILE_BYTES)
        index = [index_entry(r) for r in replays]
        write_json(index, OUT_DIR / "replays" / "index.json", MAX_FILE_BYTES)
        write_json(build_map(), OUT_DIR / "map.json", MAX_FILE_BYTES)
        for i in index:
            print(f"  {i['id']:<22} {i['outcome']:<7} {i['run'][-5:]} {i['attack_id'] or '':<5} {i['title']}")
    if args.what == "results":
        res = build_results()
        write_json(res, OUT_DIR / "results.json")
        for t in res["headline"]["types"]:
            print(f"  {t['type']:<14} {t['caught']}/{t['events']}  median {t['delay_median_s']} s")
        fa = res["headline"]["false_alarms"]
        print(f"  false alarms {fa['suspicious']} of {fa['honest_messages']:,}; misses {len(res['misses']['events'])}")


if __name__ == "__main__":
    main()
