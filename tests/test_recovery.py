"""Tests for "which side is real" (skytrust/recovery.py and the combiner's episodes)."""

from skytrust.checks.result import CheckResult, Verdict
from skytrust.combiner import Combiner, Label
from skytrust.recovery import Snapshot, continues

KM_PER_DEG_LON = 100.9          # at 25 N


def snap(t, east_km, speed=200.0, track=90.0, north_km=0.0, rss_base=None, rss_res=None, vehicle="aircraft"):
    return Snapshot(vehicle, t, t, 25.0 + north_km / 111.32, 55.0 + east_km / KM_PER_DEG_LON,
                    speed, track, rss_base, rss_res)


# --- the continuation test ----------------------------------------------------

def test_straight_continuation_passes():
    ok, detail = continues(snap(0, 0), snap(20, 4.0))          # 200 m/s x 20 s = 4 km east
    assert ok and "after the anchor" in detail


def test_position_off_the_projected_track_fails():
    ok, detail = continues(snap(0, 0), snap(20, 4.0, north_km=5))
    assert not ok and "projected track" in detail


def test_speed_off_fails():
    ok, detail = continues(snap(0, 0), snap(20, 4.0, speed=300))
    assert not ok and "speed" in detail


def test_signal_off_fails_but_missing_signal_is_skipped():
    assert not continues(snap(0, 0, rss_base=1.0), snap(20, 4.0, rss_res=9.0))[0]
    assert continues(snap(0, 0, rss_base=1.0), snap(20, 4.0, rss_res=3.0))[0]
    assert continues(snap(0, 0, rss_base=1.0), snap(20, 4.0))[0]          # not available: skipped


def test_cap_and_bad_times_fail():
    assert not continues(snap(0, 0), snap(40, 8.0))[0]          # aircraft cap is 30 s
    assert continues(snap(0, 0, speed=10, vehicle="drone"), snap(100, 1.0, speed=10, vehicle="drone"))[0]
    assert not continues(snap(10, 0), snap(10, 0))[0]           # no newer position
    assert not continues(snap(0, 0, speed=None), snap(20, 4.0))[0]   # can't project


# --- end to end with the real checks -------------------------------------------

def aircraft(t, east_km, north_km=0.0):
    return {"icao24": "896123", "time": t, "time_position": t, "last_contact": t,
            "latitude": 25.0 + north_km / 111.32, "longitude": 55.0 + east_km / KM_PER_DEG_LON,
            "geoaltitude": 10000, "velocity": 200.0, "true_track": 90.0, "on_ground": False,
            "source": "adsb.lol"}


def test_return_to_the_real_track_is_cleared_and_recorded():
    comb = Combiner(recovery=True)
    for t in range(0, 40, 10):
        comb.process(aircraft(t, 0.2 * t))                     # real: 200 m/s east
    fake = comb.process(aircraft(40, 8.0, north_km=30))        # fake position 30 km north
    back = comb.process(aircraft(50, 10.0))                    # real track again (jump back)
    later = comb.process(aircraft(60, 12.0))
    assert fake.label == Label.SUSPICIOUS
    assert back.label != Label.SUSPICIOUS and "movement" in back.discounted
    assert "returned to the track it had before t=40" in back.reasons[0]
    assert back.episode["status"] == "closed" and back.episode["start"] == 40 and back.episode["end"] == 50
    assert later.label != Label.SUSPICIOUS                     # movement's sticky flag set aside too
    assert [e["status"] for e in comb.episodes] == ["closed"]


def test_return_after_the_cap_stays_flagged():
    comb = Combiner(recovery=True)
    for t in range(0, 40, 10):
        comb.process(aircraft(t, 0.2 * t))
    for t in range(40, 80, 10):
        comb.process(aircraft(t, 0.2 * t, north_km=30))        # fake for 40 s: past the 30 s cap
    back = comb.process(aircraft(80, 16.0))
    assert back.label == Label.SUSPICIOUS and not back.discounted
    assert comb.episodes and comb.episodes[0]["status"] == "expired"


def test_recovery_is_off_by_default_and_then_the_real_track_stays_flagged():
    comb = Combiner()
    for t in range(0, 40, 10):
        comb.process(aircraft(t, 0.2 * t))
    comb.process(aircraft(40, 8.0, north_km=30))
    assert comb.process(aircraft(50, 10.0)).label == Label.SUSPICIOUS


# --- scripted verdicts (stub checks) ---------------------------------------------

class Stub:
    """A fake check that returns scripted verdicts by report time."""
    def __init__(self, name, script):
        self.name, self.script = name, script

    def check(self, report):
        v = self.script.get(report["time"], Verdict.OK)
        return CheckResult(self.name, v, f"{self.name} {v.value}")


def stub_combiner(script_by_check):
    comb = Combiner(recovery=True)
    comb.checks = [Stub(n, script_by_check.get(n, {})) for n in
                   ("movement", "dynamics", "kinematics", "rss", "route")]
    return comb


def test_rss_flag_is_never_discounted():
    S = Verdict.SUSPICIOUS
    comb = stub_combiner({"movement": {40: S, 50: S}, "rss": {50: S}})
    for t in range(0, 40, 10):
        comb.process(aircraft(t, 0.2 * t))
    comb.process(aircraft(40, 8.0, north_km=30))
    back = comb.process(aircraft(50, 10.0))                    # on track, but rss says no
    assert back.label == Label.SUSPICIOUS and not back.discounted
    assert "896123" in comb.open                               # episode still open


def test_quiet_mid_attack_reports_do_not_move_the_anchor():
    # Suspicious at 40, then a fake report nobody flags at 50 (smooth middle),
    # then the real aircraft at 60. The anchor must still be t=30, not the fake t=50.
    S = Verdict.SUSPICIOUS
    comb = stub_combiner({"movement": {40: S, 60: S}})
    for t in range(0, 40, 10):
        comb.process(aircraft(t, 0.2 * t))
    comb.process(aircraft(40, 8.0, north_km=30))
    quiet = comb.process(aircraft(50, 10.0, north_km=30))      # fake, unflagged
    assert quiet.label != Label.SUSPICIOUS
    back = comb.process(aircraft(60, 12.0))
    assert back.discounted == ["movement"] and back.episode["anchor"].t == 30


def test_stale_position_is_not_evidence_of_return():
    # Velocity-drift rows in the dataset re-send an old position with a new (fake)
    # velocity. A repeated position must not keep a recovery going.
    S = Verdict.SUSPICIOUS
    comb = stub_combiner({"movement": {40: S, 50: S}, "kinematics": {60: S}})
    for t in range(0, 40, 10):
        comb.process(aircraft(t, 0.2 * t))
    comb.process(aircraft(40, 8.0, north_km=30))
    assert comb.process(aircraft(50, 10.0)).discounted == ["movement"]
    stale = dict(aircraft(60, 10.0), time_position=50)          # same position as t=50
    assert comb.process(stale).label == Label.SUSPICIOUS


# --- pre-registered drone rule: "seen off the track first" ---------------------

def test_departs_needs_a_newer_position_off_the_projection():
    from skytrust.recovery import departs
    assert departs(snap(0, 0), snap(20, 4.0, north_km=5))          # 5 km off the projection
    assert not departs(snap(0, 0), snap(20, 4.0))                  # on the projected track
    assert not departs(snap(0, 0), snap(20, 4.0, speed=300))       # fails on speed only: not "seen off"
    assert not departs(snap(10, 0), snap(10, 0, north_km=5))       # not a newer position


def test_departure_rule_blocks_a_return_nobody_saw_leave():
    # Flagged at 40 while still ON the anchor track (e.g. a velocity attack): with the
    # rule, the report at 50 can't close the episode; without it, it does.
    S = Verdict.SUSPICIOUS
    for rule, expect_cleared in ((False, True), (True, False)):
        comb = stub_combiner({"kinematics": {40: S, 50: S}})
        comb.departure_rule = rule
        for t in range(0, 40, 10):
            comb.process(aircraft(t, 0.2 * t))
        comb.process(aircraft(40, 8.0))                            # on track, but flagged
        nxt = comb.process(aircraft(50, 10.0))
        assert (nxt.label != Label.SUSPICIOUS) == expect_cleared


def test_departure_rule_allows_a_return_after_a_departure():
    comb = Combiner(recovery=True, departure_rule=True)
    for t in range(0, 40, 10):
        comb.process(aircraft(t, 0.2 * t))
    comb.process(aircraft(40, 8.0, north_km=30))                   # seen off (opens the episode)
    back = comb.process(aircraft(50, 10.0))
    assert back.label != Label.SUSPICIOUS and back.episode["status"] == "closed"
