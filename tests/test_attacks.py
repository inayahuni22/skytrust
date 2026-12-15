"""Tests for the drone attack injector (skytrust/sim/attacks.py)."""

import copy
import math
import random

import pytest

from skytrust.sim import attacks
from skytrust.sim.drones import simulate

M_LAT = 111_320.0


@pytest.fixture(scope="module")
def base():
    return simulate(n_drones=4, duration_s=20 * 60, start_time=0.0, seed=1234)


def dist_m(a, b):
    north = (b["latitude"] - a["latitude"]) * M_LAT
    east = (b["longitude"] - a["longitude"]) * M_LAT * math.cos(math.radians(a["latitude"]))
    return math.hypot(north, east)


def spec(kind, params, icao="~d00001", start=400.0, end=500.0):
    return {"attack_id": "A001", "type": kind, "icao24": icao, "start": start, "end": end, "params": params}


def injected(base, plan, seed=1):
    run = copy.deepcopy(base)
    before = {r["msg_id"]: dict(r) for r in run.reports}
    attacks.inject(run, plan, random.Random(seed))
    return run, before


def test_plan_uses_distinct_drones_and_fixed_ranges():
    icaos = [f"~d{i:05d}" for i in range(1, 31)]
    plan = attacks.plan_attacks(random.Random(5), icaos, attacks.ROGUE + attacks.EXTERNAL, 4, 0.0, 3600)
    assert len({p["icao24"] for p in plan}) == len(plan) == 20
    for p in plan:
        assert p["start"] >= attacks.WARMUP_S
        assert 60 <= p["end"] - p["start"] <= 300


def test_jump_offsets_positions_in_the_window_only(base):
    run, before = injected(base, [spec("jump", {"offset_m": 500.0, "bearing_deg": 90.0})])
    truth = {t["msg_id"]: t for t in run.truth}
    for r in run.reports:
        if r["icao24"] != "~d00001":
            continue
        b = before[r["msg_id"]]
        if 400 <= r["time"] < 500:
            assert abs(dist_m(b, r) - 500) < 1 and r["velocity"] == b["velocity"]
            assert truth[r["msg_id"]]["injected"] and truth[r["msg_id"]]["attack_id"] == "A001"
            assert r["rss"] == b["rss"]                      # the real drone still transmits
        else:
            assert (r["latitude"], r["longitude"]) == (b["latitude"], b["longitude"])
            assert not truth[r["msg_id"]]["injected"]


def test_drift_fakes_velocity_position_only_does_not(base):
    p = {"rate_ms": 2.0, "max_offset_m": 1000.0, "bearing_deg": 0.0}
    drift, before = injected(base, [spec("drift", p)])
    pos_only, _ = injected(base, [spec("position_only", p)])
    in_window = lambda run: [r for r in run.reports if r["icao24"] == "~d00001" and 410 <= r["time"] < 500]
    assert any(r["true_track"] != before[r["msg_id"]]["true_track"] for r in in_window(drift))
    assert all(r["true_track"] == before[r["msg_id"]]["true_track"] for r in in_window(pos_only))
    last = in_window(pos_only)[-1]
    assert abs(dist_m(before[last["msg_id"]], last) - 2.0 * (last["time"] - 400)) < 1


def test_clone_adds_interleaved_messages_from_the_attacker(base):
    run, before = injected(base, [spec("clone", {"shift_m": 1000.0, "bearing_deg": 0.0})])
    truth = {t["msg_id"]: t for t in run.truth}
    added = [r for r in run.reports if r["msg_id"] not in before]
    assert added and all(r["icao24"] == "~d00001" for r in added)
    real = {r["time_position"]: r for r in base.reports if r["icao24"] == "~d00001"}
    for r in added:
        src = real[r["time"] - 1.0]                          # 1 s after the real message
        assert abs(dist_m(src, r) - 1000) < 1
        assert truth[r["msg_id"]]["injected"] and truth[r["msg_id"]]["true_lat"] is None
    assert len(run.network) == len(base.network)             # the clone gets no network fix


def test_replay_keeps_or_restamps_old_timestamps(base):
    stale, before = injected(base, [spec("replay", {"delay_s": 120.0, "restamp": False})])
    fresh, _ = injected(base, [spec("replay", {"delay_s": 120.0, "restamp": True})])
    s = [r for r in stale.reports if r["msg_id"] not in before]
    f = [r for r in fresh.reports if r["msg_id"] not in before]
    assert s and all(r["time"] - r["time_position"] == pytest.approx(120.5) for r in s)
    assert f and all(r["time"] == r["time_position"] for r in f)
    assert [r["time"] for r in stale.reports] == sorted(r["time"] for r in stale.reports)   # arrival order
