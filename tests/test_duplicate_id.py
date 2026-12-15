"""Tests for the duplicate-ID check (skytrust/checks/duplicate_id.py)."""

from skytrust.checks.duplicate_id import DuplicateIdCheck
from skytrust.checks.result import Verdict

LAT0, LON0 = 25.135, 55.230
M_LAT, M_LON = 111_320.0, 111_320.0 * 0.9053


def drone(t, east_m=None, north_m=0.0, arrival=None, icao="~d00001"):
    east = 10.0 * t if east_m is None else east_m
    return {"icao24": icao, "source": "sim_drone", "time": t if arrival is None else arrival,
            "time_position": t, "latitude": LAT0 + north_m / M_LAT, "longitude": LON0 + east / M_LON}


def run(reports):
    check = DuplicateIdCheck()
    return [check.check(r) for r in reports]


def test_honest_drone_is_ok_after_first_report():
    results = run([drone(t) for t in range(0, 100, 2)])
    assert results[0].verdict == Verdict.UNKNOWN
    assert all(r.verdict == Verdict.OK for r in results[1:])


def test_clone_interleaved_is_flagged_once_both_tracks_have_two_messages():
    live = [drone(t) for t in range(0, 100, 2)]
    clone = [drone(t + 1, east_m=10.0 * t, north_m=800.0) for t in range(40, 80, 2)]   # 800 m north, 1 s later
    stream = sorted(live + clone, key=lambda r: r["time"])
    results = dict(zip([id(r) for r in stream], run(stream)))
    first_clone = clone[0]
    assert results[id(first_clone)].verdict == Verdict.UNKNOWN          # a second position: wait
    # Counting starts when the clone track appears (t=41): clone 41, 43 and live 42, 44
    assert results[id(clone[1])].verdict == Verdict.UNKNOWN            # live has only 1 since t=41
    live44 = next(r for r in live if r["time"] == 44)
    assert results[id(live44)].verdict == Verdict.SUSPICIOUS           # both tracks have 2
    assert "0.80 km apart" in results[id(live44)].reason
    # from then on every message of the ID is suspicious: the ID is shared
    assert all(results[id(r)].verdict == Verdict.SUSPICIOUS for r in live if 44 <= r["time"] < 80)
    assert all(results[id(r)].verdict == Verdict.SUSPICIOUS for r in clone[2:])


def test_single_jump_is_not_a_duplicate():
    stream = [drone(t) for t in range(0, 40, 2)] + [drone(t, east_m=10.0 * t + 2000) for t in range(40, 100, 2)]
    results = run(stream)
    assert Verdict.SUSPICIOUS not in [r.verdict for r in results]
    assert results[-1].verdict == Verdict.OK              # the old track expired after 30 s


def test_single_glitch_is_not_a_duplicate():
    stream = [drone(t) for t in range(0, 100, 2)]
    stream[20] = drone(40, north_m=1000.0)
    results = run(stream)
    assert Verdict.SUSPICIOUS not in [r.verdict for r in results]


def test_old_stamped_message_never_starts_a_track():
    live = [drone(t) for t in range(0, 100, 2)]
    replay = [drone(t - 100 + 0.5 if t >= 100 else t - 30, arrival=t + 0.5) for t in range(40, 80, 2)]
    stream = sorted(live + replay, key=lambda r: r["time"])
    results = dict(zip([id(r) for r in stream], run(stream)))
    assert all(results[id(r)].verdict == Verdict.UNKNOWN for r in replay)
    assert "timestamp check" in results[id(replay[0])].reason
    assert all(results[id(r)].verdict == Verdict.OK for r in live[1:])


def test_restamped_replay_from_far_away_is_flagged():
    live = [drone(t) for t in range(0, 200, 2)]
    # replay of positions from 100 s earlier (1 km behind), re-stamped to now + 0.5
    replay = [drone(t + 0.5, east_m=10.0 * (t - 100)) for t in range(120, 160, 2)]
    stream = sorted(live + replay, key=lambda r: r["time"])
    results = dict(zip([id(r) for r in stream], run(stream)))
    assert results[id(replay[1])].verdict == Verdict.UNKNOWN       # live has 1 since the replay track began
    assert all(results[id(r)].verdict == Verdict.SUSPICIOUS for r in replay[2:])


def test_stale_resend_keeps_last_verdict():
    stream = [drone(t) for t in range(0, 20, 2)]
    resend = dict(stream[-1], time=stream[-1]["time"] + 1)          # same position time, arrives later
    results = run(stream + [resend])
    assert results[-1].verdict == Verdict.OK


def test_missing_position_is_unknown():
    r = drone(10)
    del r["latitude"]
    assert run([r])[0].verdict == Verdict.UNKNOWN
