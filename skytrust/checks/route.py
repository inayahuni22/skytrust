"""
Route check: is this drone inside the corridor of the route it filed?

Each filed route is a list of waypoints (lat, lon, altitude) plus a DECLARED
corridor: how far the operator says the drone may stray from the route line,
sideways and vertically (their "operational volume"). The check enforces what
was declared; it doesn't pick the width itself.

Per report:
  1. Find the route by the report's route_id. No route_id, a route that isn't
     on file, or a route filed by a different ID -> UNKNOWN.
  2. Sideways: shortest distance from the reported position to the route line
     (any leg, see limitations). Vertical: distance from the route altitude at
     that nearest point.
  3. Outside if sideways > corridor + 10 m, or vertical > corridor + 15 m. The
     extra is the GPS allowance: the corridor is where the REAL drone may be,
     the reported position adds its own error (horizontal std dev ~2 m, vertical
     ~3 m for GNSS; allowance = 5 std devs).
  4. SUSPICIOUS only after 3 reports in a row outside (6 s at 2 s reports).
     A single bad fix is the movement check's job; this check is for smooth
     departures from the route, which the other checks can't see.

Default corridor (filed with every simulated route): 30 m sideways, 20 m
vertical. Error budget: a few metres of GNSS error, wind drift of a small
multirotor (several metres in gusts), corner rounding by the autopilot, plus a
margin. Confirmed, not tuned, with split-half on honest simulated drones in
light-to-moderate wind (evaluation/validate_route.py).

Limitations:
  - Flying the route backwards or skipping legs is not detected: the check
    measures distance to the whole route line, ignoring order and timing.
  - Survey routes have lines ~80 m apart, so the corridor covers most of the
    survey area: there it means "inside the area".
  - If the drone's OWN GPS is spoofed, its autopilot follows the fake position,
    so the reports stay on the route while the real drone drifts off. That
    needs an independent position source.
  - Only as strict as what the operator declared.
"""

import math
from dataclasses import dataclass

from skytrust.checks.result import CheckResult, Verdict
from skytrust.checks.util import is_missing

CHECK_NAME = "route"

GPS_ALLOWANCE_H_M = 10.0   # 5 x GNSS horizontal std dev (~2 m)
GPS_ALLOWANCE_V_M = 15.0   # 5 x GNSS vertical std dev (~3 m)
PERSISTENCE = 3            # reports in a row outside the corridor
DEFAULT_CORRIDOR_H_M = 30.0
DEFAULT_CORRIDOR_V_M = 20.0

M_PER_DEG_LAT = 111_320.0


@dataclass
class Route:
    icao24: str
    points: list               # [(lat, lon, alt), ...] in flying order
    corridor_m: float = DEFAULT_CORRIDOR_H_M
    corridor_v_m: float = DEFAULT_CORRIDOR_V_M


def load_routes(rows):
    """Build {route_id: Route} from waypoint rows (dicts with ROUTE_COLUMNS)."""
    by_id = {}
    for r in sorted(rows, key=lambda r: (r["route_id"], int(r["seq"]))):
        route = by_id.get(r["route_id"])
        if route is None:
            h = r.get("corridor_m")
            v = r.get("corridor_v_m")
            route = by_id[r["route_id"]] = Route(
                r["icao24"], [],
                DEFAULT_CORRIDOR_H_M if is_missing(h) else float(h),
                DEFAULT_CORRIDOR_V_M if is_missing(v) else float(v))
        alt = None if is_missing(r.get("altitude")) else float(r["altitude"])
        route.points.append((float(r["latitude"]), float(r["longitude"]), alt))
    return by_id


def nearest_on_route(lat, lon, points):
    """Distance (m) from (lat, lon) to the route line, and the route altitude there.

    Works in metres east/north of the reported position (flat earth: fine over a
    few km). For each leg, the closest point on that straight segment.
    """
    m_lon = M_PER_DEG_LAT * math.cos(math.radians(lat))
    xy = [((p[1] - lon) * m_lon, (p[0] - lat) * M_PER_DEG_LAT, p[2]) for p in points]
    if len(xy) == 1:
        return math.hypot(xy[0][0], xy[0][1]), xy[0][2]
    best = (math.inf, None)
    for (x1, y1, a1), (x2, y2, a2) in zip(xy, xy[1:]):
        dx, dy = x2 - x1, y2 - y1
        length2 = dx * dx + dy * dy
        # Fraction along the leg of the point closest to the origin (the report), clamped to the leg
        f = 0.0 if length2 == 0 else max(0.0, min(1.0, -(x1 * dx + y1 * dy) / length2))
        dist = math.hypot(x1 + f * dx, y1 + f * dy)
        if dist < best[0]:
            alt = None if a1 is None or a2 is None else a1 + f * (a2 - a1)
            best = (dist, alt)
    return best


def _num(value):
    return None if is_missing(value) else float(value)


class RouteCheck:
    """Stateful check: feed it reports in time order, one call per report."""

    def __init__(self, routes, gps_h=GPS_ALLOWANCE_H_M, gps_v=GPS_ALLOWANCE_V_M, persistence=PERSISTENCE):
        self.routes = routes                # {route_id: Route}
        self.gps_h, self.gps_v, self.persistence = gps_h, gps_v, persistence
        self.strikes = {}                   # icao24 -> reports in a row outside
        self.last_time = {}
        self.last_result = {}

    def check(self, report):
        icao = report.get("icao24")
        result = self._judge(icao, report)
        self.last_result[icao] = result
        return result

    def _judge(self, icao, report):
        route_id = report.get("route_id")
        # is_missing() is for numbers (it treats any non-number as missing), so test text directly
        if not isinstance(route_id, str) or not route_id.strip():
            return self._result(Verdict.UNKNOWN, "no filed route for this ID")
        route = self.routes.get(route_id)
        if route is None:
            return self._result(Verdict.UNKNOWN, f"route {route_id} is not on file")
        if route.icao24 != icao:
            return self._result(Verdict.UNKNOWN,
                                f"route {route_id} was filed by {route.icao24}, not {icao}; not compared")

        t = _num(report.get("time_position"))
        lat, lon = _num(report.get("latitude")), _num(report.get("longitude"))
        if None in (t, lat, lon):
            return self._result(Verdict.UNKNOWN, "position or position time missing")
        if t == self.last_time.get(icao):
            # Stale re-send: not new evidence, keep the earlier verdict
            return self.last_result.get(icao) or self._result(Verdict.UNKNOWN, "repeated position")
        self.last_time[icao] = t

        side_m, route_alt = nearest_on_route(lat, lon, route.points)
        h_limit = route.corridor_m + self.gps_h
        evidence = {"route_id": route_id, "off_route_m": round(side_m, 1),
                    "corridor_m": route.corridor_m, "off_route_limit_m": h_limit}
        problems = []
        if side_m > h_limit:
            problems.append(f"{side_m:.0f} m from filed route {route_id} "
                            f"(corridor {route.corridor_m:.0f} m + {self.gps_h:.0f} m GPS allowance)")

        alt = _num(report.get("geo_altitude"))
        if alt is None:
            alt = _num(report.get("baro_altitude"))
        vertical_checked = alt is not None and route_alt is not None
        if vertical_checked:
            v_off = alt - route_alt
            v_limit = route.corridor_v_m + self.gps_v
            evidence.update({"off_altitude_m": round(v_off, 1), "corridor_v_m": route.corridor_v_m,
                             "off_altitude_limit_m": v_limit})
            if abs(v_off) > v_limit:
                problems.append(f"{abs(v_off):.0f} m {'above' if v_off > 0 else 'below'} the filed altitude "
                                f"(corridor {route.corridor_v_m:.0f} m + {self.gps_v:.0f} m GPS allowance)")

        strikes = self.strikes.get(icao, 0) + 1 if problems else 0
        self.strikes[icao] = strikes
        evidence["strikes"] = strikes
        if problems and strikes >= self.persistence:
            return self._result(Verdict.SUSPICIOUS,
                                f"{'; '.join(problems)}, {strikes} reports in a row", evidence)
        if problems:
            return self._result(Verdict.UNKNOWN,
                                f"outside the corridor, waiting for confirmation: {'; '.join(problems)}", evidence)
        note = "" if vertical_checked else " (altitude not compared: missing)"
        return self._result(Verdict.OK, f"inside the corridor of route {route_id}{note}", evidence)

    @staticmethod
    def _result(verdict, reason, evidence=None):
        return CheckResult(CHECK_NAME, verdict, reason, evidence or {})
