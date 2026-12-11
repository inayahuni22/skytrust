"""Tests for the kinematic-consistency check (skytrust/checks/kinematics.py)."""

import math

from skytrust.checks.kinematics import KinematicsCheck
from skytrust.checks.result import Verdict

M_PER_DEG = 111_195
START = (25.1, 55.3)


def fly(steps, dt, speed_fn, heading_fn, reported_speed=None, reported_heading=None,
        icao="896123", source="adsb.lol"):
    """Integrate a track and build reports.

    speed_fn/heading_fn give the TRUE motion at time t (positions follow them).
    reported_* (functions) override what the report claims, to fake mismatches.
    """
    lat, lon = START
    reports = []
    for i in range(steps):
        t = i * dt
        v, h = speed_fn(t), heading_fn(t)
        reports.append({
            "icao24": icao, "source": source, "time_position": t, "latitude": lat, "longitude": lon,
            "velocity": reported_speed(t) if reported_speed else v,
            "true_track": reported_heading(t) if reported_heading else h,
        })
        lat += v * dt * math.cos(math.radians(h)) / M_PER_DEG
        lon += v * dt * math.sin(math.radians(h)) / (M_PER_DEG * math.cos(math.radians(lat)))
    return reports


def run(reports):
    check = KinematicsCheck()
    return [check.check(r) for r in reports]


def test_consistent_straight_flight_is_ok():
    results = run(fly(10, 10, lambda t: 230, lambda t: 45))
    assert results[0].verdict == Verdict.UNKNOWN          # window not long enough yet
    assert all(r.verdict == Verdict.OK for r in results[2:])
    assert "heading" in results[-1].reason


def test_position_only_spoof_heading_mismatch_needs_two_windows():
    # Positions move east, but velocity messages still say north (attacker faked positions only)
    results = run(fly(8, 10, lambda t: 230, lambda t: 90, reported_heading=lambda t: 0))
    assert results[2].verdict == Verdict.UNKNOWN          # first mismatch: wait for confirmation
    assert "waiting for confirmation" in results[2].reason
    assert results[3].verdict == Verdict.SUSPICIOUS       # second window in a row
    assert "deg apart" in results[3].reason


def test_speed_mismatch_is_suspicious():
    # Track moves at 250 m/s, reports claim 150 m/s
    results = run(fly(8, 10, lambda t: 250, lambda t: 0, reported_speed=lambda t: 150))
    assert results[-1].verdict == Verdict.SUSPICIOUS
    assert "imply 250 m/s" in results[-1].reason


def test_turn_is_not_flagged():
    # Standard-rate turn, 3 deg/s, at 120 m/s: headings spread 90 deg per window
    results = run(fly(12, 10, lambda t: 120, lambda t: (3 * t) % 360))
    assert all(r.verdict in (Verdict.OK, Verdict.UNKNOWN) for r in results)
    assert results[-1].verdict == Verdict.OK
    assert results[-1].evidence["turning"] is True
    assert "heading_diff_deg" not in results[-1].evidence


def test_single_mismatch_then_match_resets():
    reports = fly(10, 10, lambda t: 230, lambda t: 0)
    reports[4]["latitude"] += 0.03       # one bad position (~3 km off)
    results = run(reports)
    assert all(r.verdict != Verdict.SUSPICIOUS for r in results[:4])
    assert results[-1].verdict == Verdict.OK


def test_stale_position_reuses_previous_result():
    reports = fly(5, 10, lambda t: 230, lambda t: 0)
    reports.append(dict(reports[-1]))    # same position time re-sent
    results = run(reports)
    assert results[-1] is results[-2]


def test_missing_velocity_and_heading_is_unknown():
    reports = fly(6, 10, lambda t: 230, lambda t: 0)
    for r in reports:
        r["velocity"] = None
        r["true_track"] = float("nan")
    assert run(reports)[-1].verdict == Verdict.UNKNOWN
    assert "missing" in run(reports)[-1].reason


def test_missing_heading_still_checks_speed():
    reports = fly(6, 10, lambda t: 230, lambda t: 0)
    for r in reports:
        r["true_track"] = None
    result = run(reports)[-1]
    assert result.verdict == Verdict.OK
    assert "heading not compared" in result.reason


def test_missing_position_is_unknown():
    r = fly(1, 10, lambda t: 230, lambda t: 0)[0]
    r["latitude"] = None
    assert run([r])[0].verdict == Verdict.UNKNOWN


def test_slow_aircraft_heading_not_compared():
    # Taxiing at 10 m/s with a wrong heading: heading is not compared below 50 m/s
    results = run(fly(6, 10, lambda t: 10, lambda t: 90, reported_heading=lambda t: 0))
    assert results[-1].verdict == Verdict.OK


def test_on_ground_is_unknown_even_with_frozen_velocity():
    # Taxiing at 5 m/s while the velocity field is frozen at 48 m/s (seen in legit data)
    reports = fly(8, 10, lambda t: 5, lambda t: 120, reported_speed=lambda t: 48.374152)
    for r in reports:
        r["on_ground"] = True
    results = run(reports)
    assert all(r.verdict == Verdict.UNKNOWN for r in results)
    assert "on the ground" in results[-1].reason


def test_drone_profile_short_window():
    results = run(fly(10, 2, lambda t: 12, lambda t: 180, icao="~d00001", source="sim_drone"))
    assert results[-1].verdict == Verdict.OK
    assert results[-1].evidence["window_s"] <= 8
