"""Tests for the route check (skytrust/checks/route.py)."""

from skytrust.checks.result import Verdict
from skytrust.checks.route import Route, RouteCheck, load_routes, nearest_on_route

LAT0, LON0 = 25.135, 55.230
M_LAT = 111_320.0
M_LON = 111_320.0 * 0.9053      # cos(25.135 deg)


def at(east_m, north_m):
    return LAT0 + north_m / M_LAT, LON0 + east_m / M_LON


# An L-shaped route: 1 km east, then 1 km north, at 60 m
CORNER = at(1000, 0)
ROUTE = Route("~d00001", [(*at(0, 0), 60.0), (*CORNER, 60.0), (*at(1000, 1000), 60.0)])
ROUTES = {"DRN001-R01": ROUTE}


def rep(t, east_m, north_m, alt=60.0, icao="~d00001", route_id="DRN001-R01"):
    lat, lon = at(east_m, north_m)
    return {"icao24": icao, "time_position": t, "latitude": lat, "longitude": lon,
            "geo_altitude": alt, "route_id": route_id, "source": "sim_drone"}


def run(reports, routes=ROUTES):
    check = RouteCheck(routes)
    return [check.check(r) for r in reports]


def test_distance_to_route_line():
    lat, lon = at(500, 25)                                   # 25 m north of the first leg
    dist, alt = nearest_on_route(lat, lon, ROUTE.points)
    assert abs(dist - 25) < 0.5 and alt == 60.0


def test_staying_inside_the_corridor_is_ok():
    # Wobbling up to 35 m sideways (corridor 30 + 10 allowance) and 30 m vertically
    reports = [rep(t, 50 * t, 35 * (-1) ** t, alt=60 + 30 * (-1) ** t) for t in range(1, 15)]
    assert all(r.verdict == Verdict.OK for r in run(reports))


def test_bending_off_the_route_is_suspicious_after_three_reports():
    # Flies along the first leg, then bends away north gradually: 12, 24, ... 120 m off
    reports = [rep(t, 50 * t, 0) for t in range(1, 6)] + [rep(5 + i, 250 + 50 * i, 12 * i) for i in range(1, 11)]
    results = run(reports)
    verdicts = [r.verdict for r in results]
    first_out = next(i for i, r in enumerate(results) if r.evidence.get("off_route_m", 0) > 40)
    assert verdicts[first_out] == verdicts[first_out + 1] == Verdict.UNKNOWN   # waiting
    assert verdicts[first_out + 2] == Verdict.SUSPICIOUS
    assert "from filed route DRN001-R01" in results[first_out + 2].reason


def test_single_glitch_is_not_flagged():
    reports = [rep(1, 100, 0), rep(2, 150, 200), rep(3, 200, 0), rep(4, 250, 0)]
    assert [r.verdict for r in run(reports)] == [Verdict.OK, Verdict.UNKNOWN, Verdict.OK, Verdict.OK]


def test_vertical_departure_is_suspicious():
    reports = [rep(t, 50 * t, 0, alt=60 + 40) for t in range(1, 5)]    # 40 m above: limit 20 + 15
    results = run(reports)
    assert results[2].verdict == Verdict.SUSPICIOUS
    assert "above the filed altitude" in results[2].reason


def test_corners_cut_or_overshot_stay_inside():
    # Cutting the corner by 25 m (autopilot rounding) and overshooting it by 25 m
    cut = [rep(t, 975 + t, 25 + t) for t in range(1, 5)]
    overshoot = [rep(t, 1025, 10 * t) for t in range(1, 5)]
    assert all(r.verdict == Verdict.OK for r in run(cut))
    assert all(r.verdict == Verdict.OK for r in run(overshoot))


def test_corner_shortcut_far_inside_is_suspicious():
    # Cutting the L diagonally: at the middle of the diagonal, ~350 m from both legs
    reports = [rep(t, 500 + 50 * t, 500 - 50 * t + 50) for t in range(-2, 3)]
    results = run(reports)
    assert results[2].verdict == Verdict.SUSPICIOUS


def test_missing_route_is_unknown():
    no_id = rep(1, 0, 0, route_id=None)
    not_filed = rep(1, 0, 0, route_id="DRN999-R01")
    someone_elses = rep(1, 0, 0, icao="~d00002")
    aircraft = {"icao24": "896123", "time_position": 1, "latitude": 25.2, "longitude": 55.3}
    for r in (no_id, not_filed, someone_elses, aircraft):
        assert RouteCheck(ROUTES).check(r).verdict == Verdict.UNKNOWN


def test_missing_altitude_checks_sideways_only():
    r = rep(1, 100, 0)
    r["geo_altitude"] = None
    result = RouteCheck(ROUTES).check(r)
    assert result.verdict == Verdict.OK and "altitude not compared" in result.reason


def test_backwards_or_skipped_legs_not_detected():
    # KNOWN LIMITATION: distance to the whole route ignores order and timing.
    backwards = [rep(t, 1000, 1000 - 100 * t) for t in range(1, 6)]     # second leg, wrong direction
    skipped = [rep(t, 1000, 100 * t) for t in range(1, 6)]             # starts on leg 2, never flew leg 1
    assert all(r.verdict == Verdict.OK for r in run(backwards))
    assert all(r.verdict == Verdict.OK for r in run(skipped))


def test_load_routes_reads_declared_corridor():
    rows = [{"icao24": "~d00001", "route_id": "R1", "seq": s, "latitude": 25.1 + s * 0.01,
             "longitude": 55.2, "altitude": 50.0, "corridor_m": 50.0, "corridor_v_m": ""} for s in (1, 0)]
    route = load_routes(rows)["R1"]
    assert route.corridor_m == 50.0 and route.corridor_v_m == 20.0      # missing -> default
    assert route.points[0][0] == 25.1                                    # sorted by seq
