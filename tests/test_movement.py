"""Tests for the impossible-movement check (skytrust/checks/movement.py)."""

import math

from skytrust.checks.movement import MovementCheck
from skytrust.checks.result import Verdict

M_PER_DEG = 111_195          # metres per degree of latitude (Earth radius 6371 km)
START = (25.1, 55.3)         # somewhere over Dubai


def at(east_m, north_m):
    """Lat/lon a given number of metres east/north of START."""
    lat = START[0] + north_m / M_PER_DEG
    lon = START[1] + east_m / (M_PER_DEG * math.cos(math.radians(START[0])))
    return lat, lon


def report(t, east_m, north_m, icao="896123", source="adsb.lol"):
    lat, lon = at(east_m, north_m)
    return {"icao24": icao, "time_position": t, "latitude": lat, "longitude": lon, "source": source}


def run(reports):
    check = MovementCheck()
    return [check.check(r) for r in reports]


# --- Normal flight ------------------------------------------------------------

def test_normal_aircraft_flight_is_ok():
    # Airliner flying north at 250 m/s, one report every 5 s
    results = run([report(t, 0, 250 * t) for t in range(0, 50, 5)])
    assert results[0].verdict == Verdict.UNKNOWN          # nothing to compare yet
    assert all(r.verdict == Verdict.OK for r in results[1:])
    assert results[1].evidence["implied_speed_ms"] == 250.0


def test_normal_drone_flight_is_ok():
    results = run([report(t, 15 * t, 0, icao="~d00001", source="sim_drone")
                   for t in range(0, 20, 2)])
    assert all(r.verdict == Verdict.OK for r in results[1:])


def test_drone_too_fast_but_fine_for_aircraft():
    # 40 m/s is impossible for our drones but slow for an airliner
    drone = run([report(t, 40 * t, 0, source="sim_drone") for t in (0, 2)])
    plane = run([report(t, 40 * t, 0) for t in (0, 2)])
    assert drone[1].verdict == Verdict.SUSPICIOUS
    assert plane[1].verdict == Verdict.OK


# --- Sudden jump --------------------------------------------------------------

def test_sudden_jump_is_suspicious():
    reports = [report(t, 0, 250 * t) for t in range(0, 25, 5)]
    reports.append(report(25, 20_000, 250 * 25))          # 20 km sideways in 5 s
    results = run(reports)
    assert results[-1].verdict == Verdict.SUSPICIOUS
    assert "km" in results[-1].reason
    assert results[-1].evidence["distance_m"] > 20_000


# --- Jump then smooth flight (sticky verdict) ---------------------------------

def test_jump_then_smooth_flight_stays_suspicious_for_60s():
    reports = [report(t, 0, 250 * t) for t in range(0, 25, 5)]
    # At t=25 the track jumps 20 km east, then flies smoothly north from there
    reports += [report(t, 20_000, 250 * t) for t in range(25, 120, 5)]
    results = run(reports)
    by_time = {r["time_position"]: res for r, res in zip(reports, results)}

    assert by_time[25].verdict == Verdict.SUSPICIOUS              # the jump itself
    for t in range(30, 90, 5):                                    # within 60 s after the jump
        assert by_time[t].verdict == Verdict.SUSPICIOUS, t
        assert "still on the new track" in by_time[t].reason
        assert by_time[t].evidence["sticky"] is True
    assert by_time[90].verdict == Verdict.OK                      # 65 s later: window over


def test_sticky_is_per_id():
    check = MovementCheck()
    check.check(report(0, 0, 0, icao="aaaaaa"))
    check.check(report(5, 50_000, 0, icao="aaaaaa"))              # aaaaaa jumps
    check.check(report(0, 0, 0, icao="bbbbbb"))
    other = check.check(report(5, 0, 1000, icao="bbbbbb"))        # bbbbbb flies normally
    assert other.verdict == Verdict.OK


# --- Turn ---------------------------------------------------------------------

def test_sharp_turn_is_not_flagged():
    # Drone at 20 m/s flies east, turns round inside one 2 s step, flies back west.
    # Straight-line distance across the turn is much shorter than the path flown,
    # so implied speed drops - that must NOT be flagged.
    src = dict(icao="~d00002", source="sim_drone")
    reports = [report(0, 0, 0, **src), report(2, 40, 0, **src), report(4, 60, 0, **src),
               report(6, 50, 0, **src),     # reached 70 m, came back to 50: 10 m straight line
               report(8, 10, 0, **src)]
    results = run(reports)
    assert all(r.verdict == Verdict.OK for r in results[1:])
    assert results[3].evidence["implied_speed_ms"] < 20


# --- Missing data -------------------------------------------------------------

def test_missing_position_is_unknown_and_next_report_uses_last_valid():
    reports = [report(0, 0, 0), report(5, 0, 1250)]
    gap = {"icao24": "896123", "time_position": 10, "latitude": None,
           "longitude": float("nan"), "source": "adsb.lol"}
    reports += [gap, report(15, 0, 3750)]
    results = run(reports)
    assert results[2].verdict == Verdict.UNKNOWN
    assert "missing" in results[2].reason
    assert results[3].verdict == Verdict.OK                       # compared with t=5
    assert results[3].evidence["time_gap_s"] == 10


def test_missing_time_is_unknown():
    r = report(0, 0, 0)
    r["time_position"] = None
    assert run([r])[0].verdict == Verdict.UNKNOWN


def test_time_going_backwards_is_unknown_not_suspicious():
    results = run([report(10, 0, 0), report(5, 0, 500)])
    assert results[1].verdict == Verdict.UNKNOWN
    assert "did not increase" in results[1].reason


def test_repeated_report_keeps_previous_verdict():
    results = run([report(0, 0, 0), report(5, 0, 1250), report(5, 0, 1250)])
    assert results[2] is results[1]


def test_long_gap_within_limit_is_unknown_but_impossible_jump_still_flagged():
    long_ok = run([report(0, 0, 0), report(600, 0, 100_000)])       # 10 min, 100 km
    long_bad = run([report(0, 0, 0), report(600, 0, 1_000_000)])    # 10 min, 1000 km
    assert long_ok[1].verdict == Verdict.UNKNOWN
    assert long_bad[1].verdict == Verdict.SUSPICIOUS


def test_result_to_dict_is_flat():
    d = run([report(0, 0, 0), report(5, 0, 1250)])[1].to_dict()
    assert d["check"] == "movement" and d["verdict"] == "ok" and "distance_m" in d
