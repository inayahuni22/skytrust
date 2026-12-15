"""Tests for the network-position check (skytrust/checks/network.py)."""

from skytrust.checks.network import NetworkCheck
from skytrust.checks.result import Verdict

LAT0, LON0 = 25.135, 55.230
M_LAT, M_LON = 111_320.0, 111_320.0 * 0.9053


def at(east_m, north_m=0.0):
    return LAT0 + north_m / M_LAT, LON0 + east_m / M_LON


def fixes(icao="~d00001", every=5, until=120, offset_m=0.0):
    """Network fixes of a drone flying east at 10 m/s (optionally with a constant error)."""
    out = []
    for t in range(0, until, every):
        lat, lon = at(10 * t, offset_m)
        out.append({"icao24": icao, "time": t, "latitude": lat, "longitude": lon})
    return out


def rep(t, east_m, north_m=0.0, speed=10.0, icao="~d00001"):
    lat, lon = at(east_m, north_m)
    return {"icao24": icao, "time_position": t, "latitude": lat, "longitude": lon, "velocity": speed}


def run(reports, feed, **kw):
    check = NetworkCheck(feed, **kw)
    return [check.check(r) for r in reports]


def test_agreeing_position_is_ok_including_movement_since_the_fix():
    # Reports at odd seconds: the latest fix is 1-4 s old; the drone moved 10-40 m since
    results = run([rep(t, 10 * t) for t in range(1, 60, 2)], fixes())
    assert all(r.verdict == Verdict.OK for r in results)
    assert results[1].evidence["movement_allowance_m"] == 30.0      # t=3, fix at t=0, 10 m/s


def test_position_away_from_the_network_fix_is_suspicious_after_three():
    results = run([rep(t, 10 * t, north_m=500) for t in range(2, 12, 2)], fixes())
    assert [r.verdict for r in results[:3]] == [Verdict.UNKNOWN, Verdict.UNKNOWN, Verdict.SUSPICIOUS]
    assert "where the network locates this drone" in results[2].reason


def test_within_tolerance_passes():
    # 150 m off: inside the 190 m tolerance (the network is coarse; a known limit)
    results = run([rep(t, 10 * t, north_m=150) for t in range(2, 30, 2)], fixes())
    assert all(r.verdict == Verdict.OK for r in results)


def test_only_past_fixes_are_used():
    # Report at t=3 with fixes only from t=5 on: nothing known yet
    feed = [f for f in fixes() if f["time"] >= 5]
    assert run([rep(3, 30)], feed)[0].verdict == Verdict.UNKNOWN


def test_no_fix_is_unknown():
    assert run([rep(2, 20, icao="~clone")], fixes())[0].verdict == Verdict.UNKNOWN    # not a registered modem
    assert "no network fix in the last" in run([rep(50, 500)], fixes(until=30))[0].reason   # coverage gap
