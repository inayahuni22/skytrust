"""Tests for the dynamics check (skytrust/checks/dynamics.py)."""

from skytrust.checks.dynamics import DynamicsCheck
from skytrust.checks.result import Verdict


def rep(t, speed, heading, icao="896123", source="adsb.lol"):
    return {"icao24": icao, "last_contact": t, "velocity": speed, "true_track": heading, "source": source}


def drone(t, speed, heading):
    return rep(t, speed, heading, icao="~d00001", source="sim_drone")


def run(reports):
    check = DynamicsCheck()
    return [check.check(r) for r in reports]


# --- Aircraft -----------------------------------------------------------------

def test_steady_aircraft_is_ok():
    results = run([rep(t, 230 + 0.5 * t, 90) for t in range(0, 60, 10)])
    assert results[0].verdict == Verdict.UNKNOWN
    assert all(r.verdict == Verdict.OK for r in results[1:])


def test_sudden_speed_jump_is_suspicious():
    # The dataset's velocity-drift onset: 141 -> 283 m/s in 10 s
    results = run([rep(0, 141, 36), rep(10, 283, 36)])
    assert results[1].verdict == Verdict.SUSPICIOUS
    assert "m/s2" in results[1].reason
    assert results[1].evidence["speed_change_ms"] == 142


def test_standard_rate_turn_is_ok_but_snap_turn_is_suspicious():
    ok = run([rep(t, 200, 3 * t) for t in range(0, 40, 10)])          # 3 deg/s
    bad = run([rep(0, 200, 0), rep(5, 200, 90)])                        # 18 deg/s
    assert all(r.verdict == Verdict.OK for r in ok[1:])
    assert bad[1].verdict == Verdict.SUSPICIOUS
    assert "heading turned" in bad[1].reason


def test_slow_aircraft_heading_is_not_checked():
    # Taxiing at 10 m/s: a 90 deg heading change is normal
    results = run([rep(0, 10, 0), rep(5, 10, 90)])
    assert results[1].verdict == Verdict.OK
    assert "turn_deg" not in results[1].evidence


def test_stale_velocity_uses_first_seen_time():
    # 200 m/s first seen at t=0, re-sent at 10 and 20, then 270 at t=30.
    # Measured from t=0: 70 m/s over 30 s = 2.3 m/s2 -> ok (from t=20 it would look like 7 m/s2).
    results = run([rep(0, 200, 90), rep(10, 200, 90), rep(20, 200, 90), rep(30, 270, 90)])
    assert results[1] is results[0] and results[2] is results[0]       # repeats re-use the verdict
    assert results[3].verdict == Verdict.OK
    assert results[3].evidence["time_gap_s"] == 30


# --- Drones -------------------------------------------------------------------

def test_drone_stop_and_pivot_is_ok():
    # Slows to a stop, flips 180 deg, speeds up again: vector changes stay small
    results = run([drone(0, 10, 90), drone(2, 5, 90), drone(4, 0.5, 90),
                   drone(6, 0.5, 270), drone(8, 5, 270)])
    assert all(r.verdict == Verdict.OK for r in results[1:])


def test_drone_instant_reversal_at_speed_is_suspicious():
    # 15 m/s east to 15 m/s west in 2 s = 30 m/s change = 15 m/s2
    results = run([drone(0, 15, 90), drone(2, 15, 270)])
    assert results[1].verdict == Verdict.SUSPICIOUS
    assert "velocity changed" in results[1].reason


def test_drone_without_heading_falls_back_to_speed():
    results = run([drone(0, 5, None), drone(2, 25, None)])            # 10 m/s2
    assert results[1].verdict == Verdict.SUSPICIOUS
    assert "speed changed" in results[1].reason


# --- Missing data -------------------------------------------------------------

def test_missing_speed_and_heading_is_unknown():
    results = run([rep(0, 200, 90), rep(10, None, float("nan"))])
    assert results[1].verdict == Verdict.UNKNOWN
    assert "missing" in results[1].reason


def test_missing_time_is_unknown():
    r = rep(None, 200, 90)
    assert run([r])[0].verdict == Verdict.UNKNOWN


def test_heading_missing_aircraft_still_checks_speed():
    results = run([rep(0, 200, None), rep(10, 205, None)])
    assert results[1].verdict == Verdict.OK
    assert "speed" in results[1].reason and "turn_deg" not in results[1].evidence


def test_time_going_backwards_is_unknown():
    results = run([rep(10, 200, 90), rep(5, 260, 90)])
    assert results[1].verdict == Verdict.UNKNOWN


def test_long_gap_within_limits_is_unknown():
    results = run([rep(0, 200, 90), rep(120, 230, 90)])
    assert results[1].verdict == Verdict.UNKNOWN
