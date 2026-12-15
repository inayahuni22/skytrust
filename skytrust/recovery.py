"""
"Which side is real": does a report continue an aircraft's earlier, trusted track?

Used by the combiner (skytrust/combiner.py). When an aircraft turns suspicious,
the combiner keeps its last non-suspicious report as the ANCHOR. A later report
"continues the anchor track" only if EVERY available test passes:

  position  (required) within tolerance of the anchor projected forward in a
            straight line at the anchor's speed and heading
  speed     (if both reports have one) within tolerance of the anchor's speed
  signal    (if both have rss) residual within 5.5 dB of the anchor's rss baseline

All three must pass because wrongly clearing an attack is worse than a real
aircraft staying flagged.

Tolerances (evaluation/fit_recovery.py): honest pairs on half A (legit aircraft /
honest-sim drones), straight-line projection error and speed change, p99.9 x 1.5
per time-gap group. Cap rule, fixed before any attack result was seen: an
episode expires at 300 s or when the position tolerance would exceed 5 km,
whichever comes first. Aircraft here turn a lot (New York approaches), so
projection error passes 5 km within 30-60 s: aircraft episodes expire at 30 s.
"""

import math
from dataclasses import dataclass

from skytrust.checks.rss import CONFIG as RSS_CONFIG
from skytrust.checks.util import is_missing, vehicle_class

M_PER_DEG_LAT = 111_320.0

# (upper end of the time gap s, position tolerance m, speed tolerance m/s)
TOLERANCES = {
    "aircraft": [(10, 500, 25), (30, 2800, 34)],
    "drone": [(10, 145, 25), (30, 880, 27), (60, 2340, 26), (120, 4555, 26)],
}
MAX_AGE_S = {cls: table[-1][0] for cls, table in TOLERANCES.items()}   # aircraft 30, drone 120
SIGNAL_TOL_DB = RSS_CONFIG["step_tol_db"]


def _num(value):
    return None if is_missing(value) else float(value)


@dataclass
class Snapshot:
    """What the recovery test needs from one report."""
    vehicle: str
    rx: float                 # receive time (clock for the episode cap)
    t: float                  # position time (for the projection)
    lat: float
    lon: float
    speed: float
    track: float
    rss_baseline: float       # this aircraft's own rss level (baseline, else residual)
    rss_residual: float


def snapshot(report, results, rx):
    ev = results["rss"].evidence if "rss" in results else {}
    baseline = ev.get("baseline_db", ev.get("residual_db"))
    return Snapshot(vehicle_class(report), rx, _num(report.get("time_position")),
                    _num(report.get("latitude")), _num(report.get("longitude")),
                    _num(report.get("velocity")), _num(report.get("true_track")),
                    baseline, ev.get("residual_db"))


def tolerance(vehicle, dt):
    """(position m, speed m/s) for this time gap, or None if past the episode cap."""
    for upper, pos, spd in TOLERANCES[vehicle]:
        if dt <= upper:
            return pos, spd
    return None


def continues(anchor, snap):
    """Does snap continue the anchor's track? Returns (passed, plain-English detail)."""
    if None in (anchor.t, snap.t):
        return False, "position time missing"
    dt = snap.t - anchor.t
    if dt <= 0:
        # A stale (re-sent) position is no new evidence of being back on track
        return False, "no newer position than the anchor"
    tol = tolerance(anchor.vehicle, dt)
    if tol is None:
        return False, f"{dt:.0f} s after the anchor: past the {MAX_AGE_S[anchor.vehicle]} s cap"
    pos_tol, spd_tol = tol
    if None in (anchor.lat, anchor.lon, anchor.speed, anchor.track, snap.lat, snap.lon):
        return False, "cannot project the anchor track (position, speed or heading missing)"

    # Position: project the anchor forward, compare in metres east/north
    m_lon = M_PER_DEG_LAT * math.cos(math.radians(anchor.lat))
    h = math.radians(anchor.track)
    pred_e, pred_n = anchor.speed * math.sin(h) * dt, anchor.speed * math.cos(h) * dt
    act_e, act_n = (snap.lon - anchor.lon) * m_lon, (snap.lat - anchor.lat) * M_PER_DEG_LAT
    miss = math.hypot(act_e - pred_e, act_n - pred_n)
    if miss > pos_tol:
        return False, f"{miss / 1000:.1f} km from the projected track (tolerance {pos_tol / 1000:.1f} km)"
    tests = [f"{miss:.0f} m from the projected track"]

    if snap.speed is not None:
        change = abs(snap.speed - anchor.speed)
        if change > spd_tol:
            return False, f"speed {change:.0f} m/s off the anchor's (tolerance {spd_tol} m/s)"
        tests.append(f"speed within {change:.0f} m/s")

    if anchor.rss_baseline is not None and snap.rss_residual is not None:
        shift = snap.rss_residual - anchor.rss_baseline
        if abs(shift) > SIGNAL_TOL_DB:
            return False, f"signal {shift:+.1f} dB from its earlier level (tolerance {SIGNAL_TOL_DB} dB)"
        tests.append(f"signal within {abs(shift):.1f} dB")

    return True, ", ".join(tests) + f", {dt:.0f} s after the anchor"


def departs(anchor, snap):
    """Pre-registered "seen off the track" test (NOTES.md, 2026-12-15): a report with a
    NEWER position than the anchor, inside the cap, whose position is more than the
    position tolerance from the anchor's projected track. Failing only on speed or
    signal, or a stale/missing position, does not count."""
    if None in (anchor.t, snap.t) or snap.t - anchor.t <= 0:
        return False
    if None in (anchor.lat, anchor.lon, anchor.speed, anchor.track, snap.lat, snap.lon):
        return False
    _, detail = continues(anchor, snap)
    return "from the projected track (tolerance" in detail
