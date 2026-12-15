"""Tests for the timestamp / replay check (skytrust/checks/timestamp.py)."""

import random

from skytrust.checks.result import Verdict
from skytrust.checks.timestamp import TimestampCheck

LAT0, LON0 = 25.135, 55.230
M_LAT, M_LON = 111_320.0, 111_320.0 * 0.9053


def drone(t, arrival=None, east_m=None, speed=10.0, track=90.0, alt=60.0, icao="~d00001", noise=None):
    """A drone flying east at 10 m/s, reporting every 2 s. arrival defaults to t."""
    east = 10.0 * t if east_m is None else east_m
    if noise is not None:
        east += noise.gauss(0, 2)
    return {"icao24": icao, "source": "sim_drone", "time": t if arrival is None else arrival,
            "time_position": t, "last_contact": t, "latitude": round(LAT0, 6),
            "longitude": round(LON0 + east / M_LON, 6), "geo_altitude": alt,
            "velocity": speed, "true_track": track, "on_ground": False}


def run(reports):
    check = TimestampCheck()
    return [check.check(r) for r in reports]


def honest(until=200, seed=1):
    rng = random.Random(seed)
    return [drone(t, noise=rng) for t in range(0, until, 2)]


def test_honest_drone_is_ok():
    results = run(honest())
    assert all(r.verdict == Verdict.OK for r in results)


def test_restamped_replay_is_flagged_by_content_on_the_first_copy():
    live = honest(400)
    # Replay of messages from 100 s earlier, re-stamped to arrival, 0.5 s after each live one
    replay = []
    for r in live:
        if 300 <= r["time"] < 340:
            old = dict(next(x for x in live if x["time"] == r["time"] - 100))
            t = r["time"] + 0.5
            old.update(time=t, time_position=t, last_contact=t)
            replay.append(old)
    stream = sorted(live + replay, key=lambda r: r["time"])
    results = dict(zip([id(r) for r in stream], run(stream)))
    assert all(results[id(r)].verdict == Verdict.SUSPICIOUS for r in replay)
    assert "exact copy" in results[id(replay[0])].reason
    assert all(results[id(r)].verdict == Verdict.OK for r in live)


def test_old_stamped_replay_interleaved_with_live_is_flagged_on_the_second_copy():
    live = honest(400)
    replay = []
    for r in live:
        if 300 <= r["time"] < 320:
            old = dict(next(x for x in live if x["time"] == r["time"] - 100))
            old["time"] = r["time"] + 0.5                       # arrives now, keeps its old timestamps
            replay.append(old)
    stream = sorted(live + replay, key=lambda r: r["time"])
    results = dict(zip([id(r) for r in stream], run(stream)))
    assert results[id(replay[0])].verdict == Verdict.UNKNOWN            # one failure: waiting
    assert all(results[id(r)].verdict == Verdict.SUSPICIOUS for r in replay[1:])
    assert "100 s old" in results[id(replay[1])].reason
    assert all(results[id(r)].verdict == Verdict.OK for r in live)      # live messages never flagged


def test_single_late_message_is_not_flagged():
    stream = honest(100)
    stream[20] = dict(stream[20], time=stream[20]["time"] + 5)   # one message 5 s late
    results = run(stream)
    assert results[20].verdict == Verdict.UNKNOWN
    assert Verdict.SUSPICIOUS not in [r.verdict for r in results]


def test_future_timestamp_does_not_poison_later_messages():
    stream = honest(100)
    stream[20] = dict(stream[20], time_position=500, last_contact=500)   # forged clock
    results = run(stream)
    assert "future" in results[20].reason
    assert all(r.verdict == Verdict.OK for r in results[21:])


def test_hovering_drone_repeating_itself_is_unknown_not_suspicious():
    # Hovering: speed ~0 and positions quantised, so an older message repeats exactly
    stream = [drone(t, east_m=(t // 2) % 2 * 0.1, speed=0.2) for t in range(0, 60, 2)]
    results = run(stream)
    assert all(r.verdict == Verdict.UNKNOWN for r in results)
    assert "slow" in results[5].reason


def test_parked_aircraft_on_ground_is_unknown():
    rep = lambda t, east: {"icao24": "abc123", "time": t, "time_position": t, "last_contact": t,
                           "latitude": LAT0, "longitude": LON0 + east, "velocity": 5.0,
                           "true_track": 0.0, "on_ground": "True"}
    results = run([rep(t, (t // 10) % 2 * 1e-5) for t in range(0, 100, 10)])
    assert all(r.verdict == Verdict.UNKNOWN for r in results)


def test_stale_position_resent_with_flipping_fields_is_not_a_repeat():
    # Aircraft feed: position time frozen, velocity flips between two values (seen in legit data)
    base = {"icao24": "abc123", "latitude": LAT0, "longitude": LON0, "baro_altitude": 3000.0,
            "true_track": 48.7, "on_ground": False, "time_position": 100}
    stream = [dict(base, time=100 + 10 * k, last_contact=100 + 10 * k, velocity=[250.06, 249.72][k % 2])
              for k in range(6)]
    results = run(stream)
    assert Verdict.SUSPICIOUS not in [r.verdict for r in results]


def test_missing_timestamp_is_unknown():
    r = drone(10)
    del r["time_position"], r["last_contact"]
    assert run([r])[0].verdict == Verdict.UNKNOWN


# --- post-hoc rule: same timestamp, different position -------------------------

def test_replay_stamped_with_the_live_timestamp_is_flagged():
    live = honest(400)
    replay = []
    for r in live:
        if 300 <= r["time"] < 320:
            old = dict(next(x for x in live if x["time"] == r["time"] - 100))
            old.update(time=r["time"] + 0.1, time_position=r["time"], last_contact=r["time"])
            replay.append(old)
    stream = sorted(live + replay, key=lambda r: r["time"])
    results = dict(zip([id(r) for r in stream], run(stream)))
    assert results[id(replay[0])].verdict == Verdict.UNKNOWN            # one conflict: waiting
    assert all(results[id(r)].verdict == Verdict.SUSPICIOUS for r in replay[1:])
    assert "conflicting duplicate" in results[id(replay[1])].reason
    assert all(results[id(r)].verdict == Verdict.OK for r in live)


def test_same_timestamp_same_place_is_a_resend_not_a_conflict():
    stream = honest(60)
    resend = dict(stream[-1], time=stream[-1]["time"] + 1)              # same position time, same place
    assert run(stream + [resend])[-1].verdict != Verdict.SUSPICIOUS
