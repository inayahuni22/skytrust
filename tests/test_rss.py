"""Tests for the RSS (independent-source) check (skytrust/checks/rss.py)."""

from skytrust.checks import rss_model
from skytrust.checks.rss import CONFIG, RssCheck
from skytrust.checks.result import Verdict

# A point ~50 km north-east of the fitted receiver, at cruise altitude
LAT, LON, ALT = 41.0, -73.0, 9000.0


def expected(lat=LAT, lon=LON, alt=ALT):
    d = rss_model.slant_range_m(lat, lon, alt, CONFIG["receiver_lat"], CONFIG["receiver_lon"])
    return float(rss_model.expected_rss(d, CONFIG["slope"], CONFIG["intercept"]))


def rep(t, offset_db, icao="a1b2c3", lat=LAT, lon=LON, alt=ALT, on_ground=False):
    """A report whose rss is the curve's value plus offset_db (tiny wobble so values never repeat)."""
    wobble = 0.01 * (t % 7)
    return {"icao24": icao, "time": t, "time_position": t - 1, "latitude": lat, "longitude": lon,
            "geoaltitude": alt, "on_ground": on_ground,
            "rss": round(expected(lat, lon, alt) + offset_db + wobble, 3)}


def run(reports, config=None):
    check = RssCheck(config)
    return [check.check(r) for r in reports]


def test_steady_signal_with_own_offset_is_ok():
    # A strong transponder: +6 dB above the curve all the time. Only changes count.
    results = run([rep(t, 6.0) for t in range(0, 100, 10)])
    assert all(r.verdict == Verdict.UNKNOWN for r in results[:3])     # building baseline
    assert all(r.verdict == Verdict.OK for r in results[3:])


def test_sudden_jump_needs_two_reports_in_a_row():
    reports = [rep(t, 0.0) for t in range(0, 40, 10)] + [rep(40, 15.0), rep(50, 15.0)]
    results = run(reports)
    assert results[4].verdict == Verdict.UNKNOWN
    assert "waiting for confirmation" in results[4].reason
    assert results[5].verdict == Verdict.SUSPICIOUS
    assert "stronger" in results[5].reason


def test_single_spike_is_not_flagged():
    reports = [rep(t, 0.0) for t in range(0, 40, 10)] + [rep(40, 15.0), rep(50, 0.0), rep(60, 0.0)]
    results = run(reports)
    assert [r.verdict for r in results[4:]] == [Verdict.UNKNOWN, Verdict.OK, Verdict.OK]


def test_sustained_attack_stays_flagged_until_300s_then_accepted():
    # Without the freeze, the shifted level would become the baseline after 60 s.
    reports = [rep(t, 0.0) for t in range(0, 40, 10)] + [rep(t, -15.0) for t in range(40, 400, 10)]
    results = run(reports)
    flagged = [r for r in results[5:] if r.verdict == Verdict.SUSPICIOUS]
    assert len(flagged) == 30                                   # t = 50 ... 340
    after = [r for r in results if r.evidence.get("frozen_since") is None and "accepted" in r.reason]
    assert len(after) == 1 and "accepted as the new baseline" in after[0].reason


def test_return_to_own_level_ends_the_freeze():
    reports = ([rep(t, 0.0) for t in range(0, 40, 10)] + [rep(40, 12.0), rep(50, 12.0)]
               + [rep(t, 0.0) for t in range(60, 100, 10)])
    results = run(reports)
    assert results[5].verdict == Verdict.SUSPICIOUS
    assert all(r.verdict == Verdict.OK for r in results[6:])


def test_gradual_power_ramp_passes():
    # KNOWN LIMITATION: a transmitter that raises its power slowly (1 dB per 10 s
    # report, 24 dB over 4 minutes) stays ~3.5 dB above the last minute's median,
    # under the 5.5 dB tolerance, so it is absorbed into the baseline.
    reports = [rep(t, 0.0) for t in range(0, 40, 10)] + [rep(40 + 10 * i, 1.0 * i) for i in range(1, 25)]
    results = run(reports)
    assert not any(r.verdict == Verdict.SUSPICIOUS for r in results)
    # Twice as fast (2 dB per report) the median lags ~6 dB behind and it IS caught
    fast = [rep(t, 0.0) for t in range(0, 40, 10)] + [rep(40 + 10 * i, 2.0 * i) for i in range(1, 13)]
    assert any(r.verdict == Verdict.SUSPICIOUS for r in run(fast))


def test_missing_evidence_is_unknown():
    no_rss = rep(0, 0.0)
    no_rss["rss"] = None
    bad_rss = rep(0, 0.0)
    bad_rss["rss"] = 82.16                                      # seen in the dataset
    stale_pos = rep(0, 0.0)
    stale_pos["time_position"] = -120
    ground = rep(0, 0.0, on_ground=True)
    for r in (no_rss, bad_rss, stale_pos, ground):
        assert RssCheck().check(r).verdict == Verdict.UNKNOWN


def test_repeated_rss_reuses_the_last_verdict():
    reports = [rep(t, 0.0) for t in range(0, 40, 10)]
    check = RssCheck()
    results = [check.check(r) for r in reports]
    again = dict(reports[-1], time=45)
    assert check.check(again) is results[-1]


def test_near_ground_gate_off_by_default_and_unknown_when_on():
    # Low and close to the receiver: 300 m altitude, ~5 km away
    near = dict(lat=CONFIG["receiver_lat"] + 0.045, lon=CONFIG["receiver_lon"], alt=300.0)
    reports = [rep(t, 0.0, **near) for t in range(0, 40, 10)] + [rep(40, 15.0, **near), rep(50, 15.0, **near)]
    assert run(reports)[5].verdict == Verdict.SUSPICIOUS
    gated = run(reports, {"near_ground_gate": True})
    assert all(r.verdict == Verdict.UNKNOWN for r in gated)
    assert "signal model unreliable" in gated[5].reason


def test_named_receivers_use_their_own_curve_and_baseline():
    rx = {"RXA": {"lat": 25.135, "lon": 55.230, "alt": 10.0, "slope": -25.0, "intercept": -15.0,
                  "step_tol_db": 9.0}}

    def drone(t, offset_db, receiver="RXA"):
        lat, lon, alt = 25.140, 55.230, 60.0                     # ~560 m north of RXA
        d = rss_model.slant_range_m(lat, lon, alt, 25.135, 55.230, 10.0)
        rss = float(rss_model.expected_rss(d, -25.0, -15.0)) + offset_db + 0.01 * (t % 7)
        return {"icao24": "~d00001", "last_contact": t, "time_position": t, "latitude": lat, "longitude": lon,
                "geo_altitude": alt, "rss": round(rss, 3), "receiver_id": receiver, "source": "sim_drone"}

    check = RssCheck(receivers=rx)
    steady = [check.check(drone(t, 0.0)) for t in range(0, 10, 2)]
    assert steady[-1].verdict == Verdict.OK and steady[-1].evidence["receiver_id"] == "RXA"
    small = [check.check(drone(t, 7.0)) for t in (10, 12)]               # 7 dB: under 9 dB
    assert all(r.verdict != Verdict.SUSPICIOUS for r in small)
    check = RssCheck(receivers=rx)
    for t in range(0, 10, 2):
        check.check(drone(t, 0.0))
    big = [check.check(drone(t, 12.0)) for t in (10, 12)]
    assert big[1].verdict == Verdict.SUSPICIOUS
    assert RssCheck(receivers=rx).check(drone(0, 0.0, receiver="RXZ")).verdict == Verdict.UNKNOWN
