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


def test_gps_spoof_moves_the_real_drone_but_not_its_reports():
    plan = [spec("gps_spoof", {"rate_ms": 2.0, "bearing_deg": 90.0}, start=400.0, end=500.0)]
    honest = simulate(n_drones=4, duration_s=20 * 60, start_time=0.0, seed=1234)
    run = simulate(n_drones=4, duration_s=20 * 60, start_time=0.0, seed=1234,
                   hooks=attacks.gps_spoof_hooks(plan))
    attacks.inject(run, plan, random.Random(1))
    truth = {t["msg_id"]: t for t in run.truth}
    h = {r["msg_id"]: r for r in honest.reports}
    late = [r for r in run.reports if r["icao24"] == "~d00001" and 480 <= r["time"] < 500]
    for r in late:
        t = truth[r["msg_id"]]
        real = {"latitude": t["true_lat"], "longitude": t["true_lon"]}
        assert dist_m(r, real) > 140                         # ~2 m/s x 80-100 s: reports are not where it is
        assert dist_m(r, h[r["msg_id"]]) < 15                 # ...but match the honest reports (on route)
        assert t["injected"] and t["attack_id"] == "A001"
    # The independent feed follows the REAL drone
    fix = next(f for f in run.network if f["icao24"] == "~d00001" and 490 <= f["time"] < 500)
    real = next(t for t in run.truth if t["icao24"] == "~d00001" and abs(t["time"] - fix["time"]) < 1.1)
    assert dist_m(fix, {"latitude": real["true_lat"], "longitude": real["true_lon"]}) < 250
    # Other drones are untouched (no extra randomness): identical to the honest run
    other = [r for r in run.reports if r["icao24"] == "~d00002"]
    assert all(r["latitude"] == h[r["msg_id"]]["latitude"] for r in other)


def test_replay_sametime_copies_old_content_with_the_live_timestamp(base):
    run, before = injected(base, [spec("replay_sametime", {"delay_s": 120.0})])
    added = [r for r in run.reports if r["msg_id"] not in before]
    live_times = {r["time_position"] for r in run.reports if r["msg_id"] in before and r["icao24"] == "~d00001"}
    assert added and all(r["time_position"] in live_times for r in added)        # same timestamp as a live one
    assert all(r["time"] == pytest.approx(r["time_position"] + 0.1) for r in added)


def test_default_plan_is_unchanged_by_the_extra_type():
    assert "replay_sametime" not in attacks.ALL_TYPES
