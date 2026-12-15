"""
Network-position check: does the claimed position agree with where the mobile
network locates this drone's registered modem?

This is independent evidence: the network measures the modem itself, so a
rogue operator can't edit it, a GPS-spoofed drone can't fool it (the network
locates the REAL drone), and a cloned or replayed transmitter isn't the
registered modem, so it gets no fix of its own.

Per report:
  1. Take the latest network fix for this ID at or before the report's position
     time (only the past: in real time, a later fix isn't known yet). None in
     the last 10 s -> UNKNOWN.
  2. gap = distance(claimed position, fix) - allowance for movement since the
     fix (reported speed, capped at 25 m/s, x seconds since the fix).
  3. gap > tolerance on 3 reports in a row -> SUSPICIOUS.

Tolerance: honest drones half A, p99.9 x 1.5 (evaluation/fit_independent_drones.py).
Network error is a MODELLING ASSUMPTION (~50 m rms, see skytrust/sim/radio.py).

Limitation: an offset smaller than the tolerance (190 m) passes; the network
is coarse. And no network coverage / no registered modem -> UNKNOWN only.
"""

import bisect
import math

from skytrust.checks.result import CheckResult, Verdict
from skytrust.checks.util import is_missing

CHECK_NAME = "network"
M_PER_DEG_LAT = 111_320.0

TOLERANCE_M = 190.0         # honest drones half A (run s42): gap p99.9 122 m x 1.5, rounded up
MAX_FIX_AGE_S = 10.0        # two fix intervals (one may be missing)
MAX_SPEED_MS = 25.0         # cap on the movement allowance (fastest sim drone ~20 m/s)
PERSISTENCE = 3


def _num(value):
    return None if is_missing(value) else float(value)


def _distance_m(lat1, lon1, lat2, lon2):
    north = (lat2 - lat1) * M_PER_DEG_LAT
    east = (lon2 - lon1) * M_PER_DEG_LAT * math.cos(math.radians(lat1))
    return math.hypot(north, east)


class NetworkCheck:
    """Stateful check: feed it reports in time order. fixes: iterable of
    {icao24, time, latitude, longitude} from the network feed."""

    def __init__(self, fixes=(), tolerance_m=None, persistence=PERSISTENCE):
        self.tol = TOLERANCE_M if tolerance_m is None else tolerance_m
        self.persistence = persistence
        self.fixes = {}                         # icao24 -> ([times], [(lat, lon)])
        for f in sorted(fixes, key=lambda f: f["time"]):
            times, points = self.fixes.setdefault(f["icao24"], ([], []))
            times.append(float(f["time"]))
            points.append((float(f["latitude"]), float(f["longitude"])))
        self.strikes = {}
        self.last_time = {}
        self.last_result = {}

    def check(self, report):
        icao = report.get("icao24")
        result = self._judge(icao, report)
        self.last_result[icao] = result
        return result

    def _judge(self, icao, report):
        t = _num(report.get("time_position"))
        lat, lon = _num(report.get("latitude")), _num(report.get("longitude"))
        if None in (t, lat, lon):
            return self._result(Verdict.UNKNOWN, "position or position time missing")
        if icao not in self.fixes:
            return self._result(Verdict.UNKNOWN, "no network fix for this ID (no registered modem or no coverage)")
        if t == self.last_time.get(icao):
            return self.last_result.get(icao) or self._result(Verdict.UNKNOWN, "repeated position")
        self.last_time[icao] = t

        times, points = self.fixes[icao]
        i = bisect.bisect_right(times, t) - 1          # latest fix at or before t
        if i < 0 or t - times[i] > MAX_FIX_AGE_S:
            return self._result(Verdict.UNKNOWN, f"no network fix in the last {MAX_FIX_AGE_S:.0f} s")

        age = t - times[i]
        speed = _num(report.get("velocity"))
        allowance = min(MAX_SPEED_MS, speed if speed is not None else MAX_SPEED_MS) * age
        dist = _distance_m(points[i][0], points[i][1], lat, lon)
        gap = dist - allowance
        evidence = {"network_distance_m": round(dist, 1), "fix_age_s": round(age, 1),
                    "movement_allowance_m": round(allowance, 1), "network_gap_m": round(gap, 1),
                    "network_tol_m": self.tol}

        strikes = self.strikes.get(icao, 0) + 1 if gap > self.tol else 0
        self.strikes[icao] = strikes
        evidence["strikes"] = strikes
        if strikes >= self.persistence:
            return self._result(Verdict.SUSPICIOUS,
                                f"claimed position is {dist:.0f} m from where the network locates this drone "
                                f"(tolerance {self.tol:.0f} m + {allowance:.0f} m for movement), "
                                f"{strikes} reports in a row", evidence)
        if strikes:
            return self._result(Verdict.UNKNOWN,
                                f"{dist:.0f} m from the network fix, waiting for confirmation", evidence)
        return self._result(Verdict.OK, f"claimed position agrees with the network fix ({dist:.0f} m)", evidence)

    @staticmethod
    def _result(verdict, reason, evidence=None):
        return CheckResult(CHECK_NAME, verdict, reason, evidence or {})
