"""
Impossible-movement check.

Question: could this aircraft/drone physically have moved from its last
reported position to this one in the time between the two reports?

How it works (per ID):
  1. Remember the last report that had a valid position.
  2. For a new report: time gap = new time_position - old time_position
                       distance = great-circle distance between the positions
  3. Flag if  distance > speed_limit * time_gap + noise_allowance
     Only "too far / too fast" is flagged. Implied speed (straight line) can
     only be LOWER than the real path speed (turns, orbits), so "too slow" is
     normal flying, not evidence of an attack. See NOTES.md.

Sticky verdict: after a jump, the jump target becomes the new reference, so an
attacker could jump once and then fly smoothly from the fake position with only
one flag. To prevent that, a SUSPICIOUS verdict stays on for STICKY_SECONDS
after the jump, with a reason saying the aircraft is still on the new track.

Thresholds (see NOTES.md for where they come from):
  drones:   25 m/s  + 15 m   (GPS noise measured in the simulator: <= 12 m per step)
  aircraft: 350 m/s + 300 m  (fastest airliner ground speeds ~355 m/s; 300 m covers
                              1 s of timestamp rounding at airliner speed)
"""

import math

from skytrust.checks.result import CheckResult, Verdict

CHECK_NAME = "movement"

# Per vehicle class: speed limit (m/s), noise allowance (m), longest useful gap (s)
LIMITS = {
    "drone":    {"max_speed": 25.0,  "noise_m": 15.0,  "max_gap_s": 60.0},
    "aircraft": {"max_speed": 350.0, "noise_m": 300.0, "max_gap_s": 300.0},
}

STICKY_SECONDS = 60.0     # how long a jump keeps the ID suspicious

EARTH_RADIUS_M = 6_371_000


# --- Helpers ------------------------------------------------------------------

def haversine_m(lat1, lon1, lat2, lon2):
    """Great-circle distance in metres between two lat/lon points."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def is_missing(value):
    """True for None, NaN or empty strings (pandas gives NaN for empty cells)."""
    if value is None or value == "":
        return True
    try:
        return math.isnan(float(value))
    except (TypeError, ValueError):
        return True


def vehicle_class(report):
    """Which thresholds to use. Simulated drones by source; everything else is an aircraft."""
    return "drone" if report.get("source") == "sim_drone" else "aircraft"


# --- The check ----------------------------------------------------------------

class MovementCheck:
    """Stateful check: feed it reports in time order, one call per report."""

    def __init__(self, limits=LIMITS, sticky_seconds=STICKY_SECONDS):
        self.limits = limits
        self.sticky_seconds = sticky_seconds
        self.last_valid = {}    # icao24 -> (time, lat, lon) of last report with a position
        self.last_result = {}   # icao24 -> last CheckResult (re-used for repeated reports)
        self.jump = {}          # icao24 -> info about the latest jump (for the sticky verdict)

    def check(self, report):
        """Judge one report (a dict with icao24, time_position, latitude, longitude, source)."""
        icao = report.get("icao24")
        t = report.get("time_position")
        result = self._judge(icao, t, report)
        result = self._apply_sticky(icao, t, result)
        self.last_result[icao] = result
        return result

    # -- step 1: judge this report against the previous one --------------------

    def _judge(self, icao, t, report):
        lim = self.limits[vehicle_class(report)]
        lat, lon = report.get("latitude"), report.get("longitude")

        if is_missing(t) or is_missing(lat) or is_missing(lon):
            return self._result(Verdict.UNKNOWN, "position or position time missing")

        t, lat, lon = float(t), float(lat), float(lon)
        prev = self.last_valid.get(icao)
        if prev is None:
            self.last_valid[icao] = (t, lat, lon)
            return self._result(Verdict.UNKNOWN, "first position for this ID, nothing to compare with")

        prev_t, prev_lat, prev_lon = prev
        gap = t - prev_t
        dist = haversine_m(prev_lat, prev_lon, lat, lon)
        allowed = lim["max_speed"] * max(gap, 0) + lim["noise_m"]
        evidence = {
            "distance_m": round(dist, 1),
            "time_gap_s": round(gap, 2),
            "implied_speed_ms": round(dist / gap, 1) if gap > 0 else None,
            "allowed_m": round(allowed, 1),
            "speed_limit_ms": lim["max_speed"],
        }

        # Same position time and (almost) same place: a repeat, not new evidence
        if gap == 0 and dist <= lim["noise_m"]:
            previous = self.last_result.get(icao)
            if previous is not None:
                return previous
            return self._result(Verdict.UNKNOWN, "repeated report, no new position", evidence)

        # Time standing still or going backwards: the timestamp check owns this
        if gap <= 0:
            return self._result(
                Verdict.UNKNOWN,
                "position time did not increase; cannot judge movement (see timestamp check)",
                evidence)

        # From here the gap is positive: this report becomes the new reference
        self.last_valid[icao] = (t, lat, lon)

        if dist > allowed:
            self.jump[icao] = {"time": t, "distance_m": dist}
            return self._result(
                Verdict.SUSPICIOUS,
                f"moved {dist / 1000:.2f} km in {gap:.1f} s "
                f"({dist / gap:.0f} m/s); limit is {lim['max_speed']:.0f} m/s",
                evidence)

        if gap > lim["max_gap_s"]:
            return self._result(
                Verdict.UNKNOWN,
                f"gap of {gap:.0f} s is too long to judge movement",
                evidence)

        return self._result(Verdict.OK, "movement is physically possible", evidence)

    # -- step 2: keep a recent jump visible ------------------------------------

    def _apply_sticky(self, icao, t, result):
        """If this ID jumped in the last STICKY_SECONDS, stay suspicious."""
        jump = self.jump.get(icao)
        if jump is None or result.verdict == Verdict.SUSPICIOUS:
            return result
        if is_missing(t) or float(t) - jump["time"] > self.sticky_seconds:
            return result
        since = float(t) - jump["time"]
        evidence = dict(result.evidence)
        evidence.update({"sticky": True, "jump_time": jump["time"],
                         "jump_distance_m": round(jump["distance_m"], 1)})
        return self._result(
            Verdict.SUSPICIOUS,
            f"jumped {jump['distance_m'] / 1000:.2f} km at t={jump['time']:.0f} "
            f"({since:.0f} s ago), still on the new track",
            evidence)

    @staticmethod
    def _result(verdict, reason, evidence=None):
        return CheckResult(CHECK_NAME, verdict, reason, evidence or {})
