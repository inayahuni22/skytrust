"""
Turn combiner output into the JSON the dashboard reads (Week 4).

One place for the format. scripts/export_dashboard.py uses it for the static
replays, and the FastAPI app will use it for live data, so the dashboard reads
the same shape from either source. Nothing here decides a label: labels and
reasons come from the checks and the combiner; this only writes them down.

A report entry (one position report after all checks ran):
  t         seconds since the replay's t0, 0.1 s
  id        icao24
  lat, lon  5 decimals (~1 m); alt metres or null
  label     trusted / trusted_consistent / unknown / suspicious
  v         one letter per check, in CHECKS order: O ok, U unknown, S suspicious
  reasons   {check: reason}. All checks when full=True, else only checks that
            are not OK. Omitted when empty.
  combined  the combiner's reasons joined with "; ". Present when full=True or
            the label is not Trusted (a Trusted reason can be read off v).
  truth     honest / injected / after_attack: evaluation ground truth, added
            AFTER the checks ran (they never see it). Omitted for live data.

Alert episodes (display only, NOT the combiner's recovery episodes, which stay
off): one stretch of Suspicious reports on one ID, where a gap of more than
EPISODE_GAP_S without a Suspicious report ends the stretch. The gap only
groups flags for the alert list; it changes no verdict.

Exported files: scripts/export_dashboard.py writes them to EXPORT_DIR, and the
local FastAPI app reads them back with read_export, so both serve the same files.
"""

import json
import math
from pathlib import Path

from skytrust.checks.result import Verdict
from skytrust.combiner import INDEPENDENT_CHECKS, Label

SCHEMA = 1
CHECKS = ["movement", "dynamics", "kinematics", "rss", "route", "network", "timestamp", "duplicate_id"]
CODES = {Verdict.OK: "O", Verdict.UNKNOWN: "U", Verdict.SUSPICIOUS: "S"}
TRUSTED_LABELS = {Label.TRUSTED.value, Label.CONSISTENT.value}
EPISODE_GAP_S = 10.0     # display grouping only: clone/replay flags arrive every 1-2 s
EXPORT_DIR = Path(__file__).resolve().parent.parent / "dashboard" / "public" / "data"


class SchemaMismatch(ValueError):
    """An exported file was written for a different SCHEMA: re-run the export."""


def read_export(rel_path, data_dir=EXPORT_DIR):
    """Load one exported JSON file (e.g. "results.json", "replays/index.json").
    A file that carries a "schema" number must match SCHEMA (lists like index.json
    carry none). Raises FileNotFoundError if the export has not been run."""
    obj = json.loads((Path(data_dir) / rel_path).read_text(encoding="utf-8"))
    if isinstance(obj, dict) and "schema" in obj and obj["schema"] != SCHEMA:
        raise SchemaMismatch(f"{rel_path} has schema {obj['schema']}, expected {SCHEMA}")
    return obj


def _num(x, digits):
    """Round a number; None/NaN/empty -> None (JSON null)."""
    if x is None or x == "":
        return None
    x = float(x)
    return None if math.isnan(x) else round(x, digits)


def verdict_code(results):
    """{check: CheckResult} -> 'OOUSOOOO' (one letter per check, CHECKS order)."""
    return "".join(CODES[results[c].verdict] if c in results else "U" for c in CHECKS)


def flagged_checks(code):
    """Checks that said SUSPICIOUS, from a verdict code."""
    return [c for c, letter in zip(CHECKS, code) if letter == "S"]


def severity(flagged):
    """Display severity of one Suspicious report, from the checks that flagged it.
    high:   an independent source (rss, network) flagged it, or 2+ checks agree
    medium: one self-consistency check alone
    None:   not suspicious (Unknown is never an alert)"""
    if not flagged:
        return None
    if set(flagged) & INDEPENDENT_CHECKS or len(flagged) >= 2:
        return "high"
    return "medium"


def report_entry(report, decision, t0, full=False, truth=None):
    """One report + its Decision -> a compact dict (see module docstring)."""
    entry = {
        "t": round(float(report["time"]) - t0, 1),
        "id": report["icao24"],
        "lat": _num(report.get("latitude"), 5),
        "lon": _num(report.get("longitude"), 5),
        "alt": _num(report.get("geo_altitude", report.get("baro_altitude")), 0),
        "label": decision.label.value,
        "v": verdict_code(decision.results),
    }
    reasons = {c: r.reason for c, r in decision.results.items()
               if full or r.verdict != Verdict.OK}
    if reasons:
        entry["reasons"] = {c: reasons[c] for c in CHECKS if c in reasons}
    if full or entry["label"] not in TRUSTED_LABELS:
        entry["combined"] = "; ".join(decision.reasons)
    if truth is not None:
        entry["truth"] = truth
    return entry


def alert_episodes(entries, gap_s=EPISODE_GAP_S):
    """Group Suspicious report entries into display episodes (see module docstring).
    entries must be in arrival order. truth per episode (when entries carry it):
      attack        it contains an injected/falsified message
      after_attack  only the real aircraft after its attack ended (the jump back)
      false_alarm   only honest messages"""
    out, current = [], {}
    for e in entries:
        if e["label"] != Label.SUSPICIOUS.value:
            continue
        flagged = flagged_checks(e["v"])
        ep = current.get(e["id"])
        if ep is None or e["t"] - ep["end"] > gap_s:
            ep = {"id": e["id"], "start": e["t"], "end": e["t"], "reports": 0,
                  "onset_checks": flagged, "_checks": set(), "_truth": set(), "severity": "medium"}
            current[e["id"]] = ep
            out.append(ep)
        ep["end"] = e["t"]
        ep["reports"] += 1
        ep["_checks"].update(flagged)
        if "truth" in e:
            ep["_truth"].add(e["truth"])
        if severity(flagged) == "high":
            ep["severity"] = "high"
    for ep in out:
        checks = ep.pop("_checks")
        ep["checks"] = [c for c in CHECKS if c in checks]
        truths = ep.pop("_truth")
        if truths:
            ep["truth"] = ("attack" if "injected" in truths
                           else "after_attack" if "after_attack" in truths else "false_alarm")
    return out
