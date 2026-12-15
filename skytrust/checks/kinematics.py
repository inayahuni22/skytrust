"""
Kinematic-consistency check: do the reported speed and heading agree with how
the positions actually move?

Targets position-only spoofing: ADS-B sends position and velocity in separate
message types, so an attacker who fakes only positions leaves velocity reports
that disagree with the track (and vice versa). It CANNOT catch attackers who
fake both consistently, like the Mendeley dataset's labels 1 and 3 (see NOTES.md).

How it works (per ID):
  1. Keep the reports from the last WINDOW seconds that brought a NEW position
     (stale re-sends with the same position time are skipped).
  2. Implied motion: distance and direction from the oldest to the newest
     position in the window. Over 30 s, timestamp rounding (whole seconds) and
     GPS noise matter far less than over a single 10 s step.
  3. Reported motion: average reported speed and mean reported heading over
     the same window.
  4. Turn handling: if the reported headings in the window spread more than
     turn_tol_deg, the aircraft says it is turning. Then the straight line is a
     chord (shorter, pointing the average way), so heading is not compared and
     speed is only flagged if implied is too HIGH.
  5. On the ground: not compared (UNKNOWN). Reported velocity is often frozen
     at the last airborne value after landing.
  6. Persistence: a mismatch must happen in `persistence` windows in a row
     before SUSPICIOUS. A single mismatch gives UNKNOWN ("waiting for
     confirmation"); a matching window resets the count.

Tolerances: speed tolerance = max(abs floor, relative x reported speed);
heading tolerance in degrees. Aircraft values derived from half of the legit
Mendeley aircraft (split by ID) and confirmed on the other half; drone values
from the honest simulator. See evaluation/validate_kinematics.py and NOTES.md.
"""

import math
from collections import deque

from skytrust.checks.result import CheckResult, Verdict
from skytrust.checks.util import angle_diff, is_missing, vehicle_class

CHECK_NAME = "kinematics"
EARTH_RADIUS_M = 6_371_000

PROFILES = {
    "aircraft": {
        "window_s": 30.0, "min_points": 3, "min_span_s": 18.0,
        # From legit half A (airborne windows), p99.9 x 1.5, rounded up:
        "speed_abs_tol": 5.0,      # m/s, for slow windows   (measured 4.54)
        "speed_rel_tol": 0.09,     # fraction of speed       (measured 0.085)
        "heading_tol": 5.0,        # degrees                 (measured 4.8)
        "turn_tol_deg": 10.0,      # reported headings spreading more = turning
        "min_heading_speed": 50.0, # m/s; slower: heading not compared
        "persistence": 2,
    },
    "drone": {
        "window_s": 8.0, "min_points": 4, "min_span_s": 5.0,
        # From honest-sim half A, p99.9 x 1.5, rounded up (re-derived on the
        # honest run 20261215_111758_s42: sim v3 + radio, wind 10 m/s). The sim has no windows
        # under 3 m/s, so the abs floor stays at the physics default (GPS noise).
        "speed_abs_tol": 2.0,      # m/s
        "speed_rel_tol": 0.32,     # (s42 run: 0.306; v3: 0.315; speed-up/braking phases)
        "heading_tol": 16.0,       # degrees (honest s42 run: 15.6; v3: 14.2; v2: 13.5)
        "turn_tol_deg": 10.0,
        "min_heading_speed": 3.0,
        "persistence": 2,
    },
}


def _num(value):
    return None if is_missing(value) else float(value)


def _distance_and_bearing(lat1, lon1, lat2, lon2):
    """Great-circle distance (m) and initial compass bearing (deg) from point 1 to 2."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    dist = 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return dist, math.degrees(math.atan2(y, x)) % 360


def _on_ground(value):
    """on_ground comes as a bool, or as text when read back from CSV."""
    return value is True or str(value).strip().lower() in ("true", "1")


def _mean_heading(headings):
    """Circular mean (so the mean of 350 and 10 is 0, not 180)."""
    s = sum(math.sin(math.radians(h)) for h in headings)
    c = sum(math.cos(math.radians(h)) for h in headings)
    return math.degrees(math.atan2(s, c)) % 360


class KinematicsCheck:
    """Stateful check: feed it reports in time order, one call per report."""

    def __init__(self, profiles=PROFILES):
        self.profiles = profiles
        self.windows = {}       # icao24 -> deque of (t, lat, lon, speed, heading)
        self.strikes = {}       # icao24 -> mismatching windows in a row
        self.last_result = {}

    def check(self, report):
        icao = report.get("icao24")
        result = self._judge(icao, report)
        self.last_result[icao] = result
        return result

    def _judge(self, icao, report):
        prof = self.profiles[vehicle_class(report)]
        t = _num(report.get("time_position"))
        lat, lon = _num(report.get("latitude")), _num(report.get("longitude"))
        if None in (t, lat, lon):
            return self._result(Verdict.UNKNOWN, "position or position time missing")

        win = self.windows.setdefault(icao, deque())
        if _on_ground(report.get("on_ground")):
            # On the ground the reported velocity is often frozen at the last airborne
            # value (seen in the legit data: 48.374152 m/s for minutes while taxiing),
            # and taxiing turns constantly. Not compared; start a fresh window later.
            win.clear()
            self.strikes[icao] = 0
            return self._result(Verdict.UNKNOWN, "on the ground: reported velocity not reliable, not compared")

        if win and t <= win[-1][0]:
            if t == win[-1][0]:     # stale re-send: not new evidence
                return self.last_result.get(icao) or self._result(Verdict.UNKNOWN, "repeated position")
            return self._result(Verdict.UNKNOWN, "position time did not increase (see timestamp check)")

        win.append((t, lat, lon, _num(report.get("velocity")), _num(report.get("true_track"))))
        while win[0][0] < t - prof["window_s"]:
            win.popleft()
        span = win[-1][0] - win[0][0]
        if len(win) < prof["min_points"] or span < prof["min_span_s"]:
            return self._result(Verdict.UNKNOWN,
                                f"only {len(win)} positions over {span:.0f} s; need a longer window")

        # Implied motion: oldest -> newest position in the window
        dist, course = _distance_and_bearing(win[0][1], win[0][2], win[-1][1], win[-1][2])
        implied = dist / span
        speeds = [p[3] for p in win if p[3] is not None]
        headings = [p[4] for p in win if p[4] is not None]
        evidence = {"window_s": round(span, 1), "points": len(win),
                    "implied_speed_ms": round(implied, 1), "implied_course_deg": round(course, 1)}
        problems, checked = [], []

        # Speed part
        reported = None
        turning = False
        if len(headings) >= 2:
            mean_h = _mean_heading(headings)
            turning = max(angle_diff(h, mean_h) for h in headings) > prof["turn_tol_deg"]
            evidence.update({"reported_heading_deg": round(mean_h, 1), "turning": turning})
        if len(speeds) >= 2:
            reported = sum(speeds) / len(speeds)
            diff = implied - reported
            tol = max(prof["speed_abs_tol"], prof["speed_rel_tol"] * reported)
            evidence.update({"reported_speed_ms": round(reported, 1), "speed_diff_ms": round(diff, 1),
                             "speed_tol_ms": round(tol, 1)})
            checked.append("speed")
            too_fast = diff > tol
            too_slow = not turning and -diff > tol      # during turns the chord is short: allowed
            if too_fast or too_slow:
                problems.append(f"positions imply {implied:.0f} m/s but reported speed is "
                                f"{reported:.0f} m/s (tolerance {tol:.0f} m/s)")

        # Heading part: only when flying straight and fast enough for heading to mean something
        if len(headings) >= 2 and not turning and reported is not None \
                and reported >= prof["min_heading_speed"]:
            hdiff = angle_diff(course, mean_h)
            evidence.update({"heading_diff_deg": round(hdiff, 1), "heading_tol_deg": prof["heading_tol"]})
            checked.append("heading")
            if hdiff > prof["heading_tol"]:
                problems.append(f"positions move towards {course:.0f} deg but reported heading is "
                                f"{mean_h:.0f} deg ({hdiff:.0f} deg apart, tolerance {prof['heading_tol']:.0f})")

        if not checked:
            return self._result(Verdict.UNKNOWN, "speed/heading missing in window", evidence)

        strikes = self.strikes.get(icao, 0) + 1 if problems else 0
        self.strikes[icao] = strikes
        evidence["strikes"] = strikes
        if problems and strikes >= prof["persistence"]:
            return self._result(Verdict.SUSPICIOUS,
                                f"{'; '.join(problems)} ({strikes} windows in a row)", evidence)
        if problems:
            return self._result(Verdict.UNKNOWN,
                                f"possible mismatch, waiting for confirmation: {'; '.join(problems)}", evidence)
        note = "" if "heading" in checked else " (heading not compared: turning, slow or missing)"
        return self._result(Verdict.OK, f"reported {' and '.join(checked)} match the track{note}", evidence)

    @staticmethod
    def _result(verdict, reason, evidence=None):
        return CheckResult(CHECK_NAME, verdict, reason, evidence or {})
