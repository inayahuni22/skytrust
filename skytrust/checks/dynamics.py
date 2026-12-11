"""
Dynamics check: impossible changes in REPORTED speed and heading.

Question: could this aircraft/drone really have changed its reported speed and
direction this much in the time between two reports?

This looks only at the velocity fields (speed, heading), not at positions, so it
catches attacks that alter reported velocity even when the fake positions are
made to match (e.g. the dataset's velocity drift: 141 -> 283 m/s in 10 s).

Two profiles, because the physics differs:

  aircraft (fixed-wing): speed and direction change by different means
    - speed:   thrust/drag.  Limit 5 m/s2 (airliners rarely exceed ~3 m/s2,
               even on the take-off roll) + 2 m/s allowance for rounding/noise.
    - heading: banking. Limit 6 deg/s (a standard-rate turn is 3 deg/s; steep
               turns ~5 deg/s) + 3 deg allowance. Only checked when both reports
               are above 50 m/s; below that (taxiing, slow) heading jumps freely.

  drone (multirotor): one limit on the whole velocity vector
    - A multirotor accelerates by tilting; the tilt caps its total horizontal
      acceleration at g * tan(tilt). Typical max tilt ~30 deg -> ~5.7 m/s2,
      rounded to 6 m/s2. + 2 m/s allowance for GPS speed/heading noise.
    - Using the vector (speed AND direction together) handles stop-and-pivot:
      a hovering drone can face any new direction, and at near-zero speed a
      180 deg heading flip is a tiny change in the vector.

Stale velocity: receivers often re-send the same velocity value. A repeat is
not new evidence. When the value finally changes, we measure from when the
previous value was FIRST seen. That spreads the change over the longest
possible time, i.e. the gentlest possible acceleration, to avoid false alarms.

Timestamps: last_contact (when the latest message, e.g. velocity, arrived),
falling back to time_position.
"""

import math

from skytrust.checks.result import CheckResult, Verdict
from skytrust.checks.util import angle_diff, is_missing, vehicle_class

CHECK_NAME = "dynamics"

PROFILES = {
    "aircraft": {
        "mode": "separate",
        "max_accel": 5.0,         # m/s2, change in speed
        "speed_noise": 2.0,       # m/s allowance
        "max_turn": 6.0,          # deg/s, change in heading
        "heading_noise": 3.0,     # deg allowance
        "min_turn_speed": 50.0,   # m/s; below this, heading is not checked
        "max_gap_s": 60.0,
    },
    "drone": {
        "mode": "vector",
        "max_accel": 6.0,         # m/s2, change in velocity vector
        "speed_noise": 2.0,       # m/s allowance
        "max_gap_s": 20.0,
    },
}


def _time_of(report):
    t = report.get("last_contact")
    return report.get("time_position") if is_missing(t) else t


def _num(value):
    return None if is_missing(value) else float(value)


class DynamicsCheck:
    """Stateful check: feed it reports in time order, one call per report."""

    def __init__(self, profiles=PROFILES):
        self.profiles = profiles
        self.reference = {}     # icao24 -> (first_seen_time, speed, heading)
        self.last_result = {}   # icao24 -> last CheckResult (re-used for repeats)

    def check(self, report):
        icao = report.get("icao24")
        result = self._judge(icao, report)
        self.last_result[icao] = result
        return result

    def _judge(self, icao, report):
        prof = self.profiles[vehicle_class(report)]
        t = _num(_time_of(report))
        speed = _num(report.get("velocity"))
        heading = _num(report.get("true_track"))

        if t is None:
            return self._result(Verdict.UNKNOWN, "report time missing")
        if speed is None and heading is None:
            return self._result(Verdict.UNKNOWN, "speed and heading missing")

        ref = self.reference.get(icao)
        if ref is None:
            self.reference[icao] = (t, speed, heading)
            return self._result(Verdict.UNKNOWN, "first speed/heading for this ID, nothing to compare with")

        ref_t, ref_speed, ref_heading = ref
        if speed == ref_speed and heading == ref_heading:
            # Same values re-sent: stale, not new evidence. Keep the first-seen time.
            return self.last_result.get(icao) or self._result(Verdict.UNKNOWN, "repeated velocity report")

        gap = t - ref_t
        if gap <= 0:
            return self._result(Verdict.UNKNOWN,
                                "report time did not increase; cannot judge change (see timestamp check)")

        self.reference[icao] = (t, speed, heading)
        evidence = {"time_gap_s": round(gap, 2), "prev_speed_ms": ref_speed, "speed_ms": speed,
                    "prev_heading_deg": ref_heading, "heading_deg": heading}
        problems, checked = [], []

        if prof["mode"] == "separate":
            self._check_speed(prof, ref_speed, speed, gap, evidence, problems, checked)
            self._check_turn(prof, ref_speed, speed, ref_heading, heading, gap, evidence, problems, checked)
        else:
            self._check_vector(prof, ref_speed, speed, ref_heading, heading, gap, evidence, problems, checked)

        if problems:
            return self._result(Verdict.SUSPICIOUS, "; ".join(problems), evidence)
        if not checked:
            return self._result(Verdict.UNKNOWN, "not enough speed/heading data to compare", evidence)
        if gap > prof["max_gap_s"]:
            return self._result(Verdict.UNKNOWN, f"gap of {gap:.0f} s is too long to judge changes", evidence)
        return self._result(Verdict.OK, f"{' and '.join(checked)} change is physically possible", evidence)

    # -- the individual parts --------------------------------------------------

    @staticmethod
    def _check_speed(prof, v1, v2, gap, evidence, problems, checked):
        if v1 is None or v2 is None:
            return
        change = abs(v2 - v1)
        allowed = prof["max_accel"] * gap + prof["speed_noise"]
        evidence.update({"speed_change_ms": round(change, 2), "speed_allowed_ms": round(allowed, 2)})
        checked.append("speed")
        if change > allowed:
            problems.append(f"speed changed {v1:.0f} -> {v2:.0f} m/s in {gap:.1f} s "
                            f"({change / gap:.1f} m/s2); limit is {prof['max_accel']:.0f} m/s2")

    @staticmethod
    def _check_turn(prof, v1, v2, h1, h2, gap, evidence, problems, checked):
        if None in (v1, v2, h1, h2):
            return
        if min(v1, v2) < prof["min_turn_speed"]:
            return                          # too slow for heading to mean much
        turn = angle_diff(h1, h2)
        allowed = prof["max_turn"] * gap + prof["heading_noise"]
        evidence.update({"turn_deg": round(turn, 1), "turn_allowed_deg": round(allowed, 1)})
        checked.append("heading")
        if turn > allowed:
            problems.append(f"heading turned {turn:.0f} deg in {gap:.1f} s "
                            f"({turn / gap:.1f} deg/s); limit is {prof['max_turn']:.0f} deg/s")

    @staticmethod
    def _check_vector(prof, v1, v2, h1, h2, gap, evidence, problems, checked):
        if v1 is None or v2 is None:
            return
        if h1 is None or h2 is None:
            # No direction: fall back to the speed change (never bigger than the vector change)
            change = abs(v2 - v1)
            what = "speed"
        else:
            a1, a2 = math.radians(h1), math.radians(h2)
            change = math.hypot(v2 * math.sin(a2) - v1 * math.sin(a1),
                                v2 * math.cos(a2) - v1 * math.cos(a1))
            what = "velocity"
        allowed = prof["max_accel"] * gap + prof["speed_noise"]
        evidence.update({"velocity_change_ms": round(change, 2), "velocity_allowed_ms": round(allowed, 2)})
        checked.append(what)
        if change > allowed:
            problems.append(f"{what} changed by {change:.1f} m/s in {gap:.1f} s "
                            f"({change / gap:.1f} m/s2); limit is {prof['max_accel']:.0f} m/s2")

    @staticmethod
    def _result(verdict, reason, evidence=None):
        return CheckResult(CHECK_NAME, verdict, reason, evidence or {})
