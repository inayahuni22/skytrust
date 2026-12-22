"""Tests for the live sources (skytrust/live.py) and GET /api/live."""

import pytest
from fastapi.testclient import TestClient

from skytrust import live
from skytrust.api.app import create_app
from skytrust.serialize import CHECKS, SCHEMA

BOOT = 1_800_000_000.0


class FakeClock:
    """A clock the test moves by hand, so the feed is deterministic."""

    def __init__(self, t=BOOT):
        self.t = t

    def __call__(self):
        return self.t


def sim(attack=None):
    clock = FakeClock()
    return live.SimFeed(attack=attack, clock=clock), clock


def test_sim_first_frame_has_warmup_history_but_nothing_from_the_future():
    feed, _ = sim()
    f = feed.frame()
    assert f["schema"] == SCHEMA and f["source"] == "sim" and f["attack"] is None
    assert f["now"] == live.SIM_WARMUP_S                    # t = 0 is the start of the warm-up
    assert f["reports"], "warm-up should already be labelled"
    assert all(f["now"] - f["history_s"] < r["t"] <= f["now"] for r in f["reports"])
    assert len(f["active"]) == live.SIM_DRONES
    r = f["reports"][-1]
    assert set(r) >= {"t", "id", "lat", "lon", "alt", "label", "v"} and len(r["v"]) == len(CHECKS)
    assert "truth" not in r                                 # live data carries no ground truth
    for a in f["aircraft"]:                                 # routes are sent once flown
        assert set(a["routes"]) <= set(f["routes"])


def test_since_returns_only_newer_reports():
    feed, clock = sim()
    first = feed.frame()
    clock.t += 10
    nxt = feed.frame(since=first["now"])
    assert nxt["now"] == first["now"] + 10
    assert nxt["reports"] and all(first["now"] < r["t"] <= nxt["now"] for r in nxt["reports"])
    # About one report per drone every 2 s
    assert 3 * live.SIM_DRONES <= len(nxt["reports"]) <= 6 * live.SIM_DRONES
    # Nothing new without time passing
    assert feed.frame(since=nxt["now"])["reports"] == []


def test_honest_sim_drones_are_trusted():
    feed, clock = sim()
    clock.t += 60
    labels = [r["label"] for r in feed.frame()["reports"]]
    assert labels.count("trusted") / len(labels) > 0.9
    assert "suspicious" not in labels


def test_injected_clone_is_flagged_on_the_victim_only():
    feed, clock = sim(attack="clone")
    a = feed.frame()["attack"]
    assert a["type"] == "clone" and a["start"] == live.SIM_WARMUP_S + live.ATTACK_AT_S
    assert a["end"] - a["start"] == live.ATTACK_DURATION_S
    clock.t += live.ATTACK_AT_S + 30                        # 30 s into the attack
    reports = feed.frame()["reports"]
    flagged = {r["id"] for r in reports if r["label"] == "suspicious"}
    assert flagged == {a["victim"]}


def test_unknown_attack_is_refused():
    with pytest.raises(ValueError):
        live.SimFeed(attack="teleport", clock=FakeClock())
    with pytest.raises(ValueError):
        live.check_config("radar", None)
    with pytest.raises(ValueError):
        live.check_config("adsb", "clone")


# --- adsb -------------------------------------------------------------------------

def plane(hex_, lat, lon, seen=1.0):
    return {"hex": hex_, "flight": "UAE1  ", "lat": lat, "lon": lon, "alt_baro": 10000, "alt_geom": 10200,
            "gs": 250, "track": 90.0, "baro_rate": 0, "seen": seen, "seen_pos": seen, "type": "adsb_icao"}


def test_adsb_poll_labels_aircraft_in_the_box_only():
    clock = FakeClock()
    calls = []

    def fetch():
        calls.append(clock.t)
        return clock.t, [plane("896123", 25.2, 55.3), plane("aaaaaa", 30.0, 55.3)]   # second is outside

    feed = live.AdsbFeed(fetch=fetch, clock=clock)
    feed.poll_once()
    f = live.LiveFeed.frame(feed)                           # frame without starting the poll thread
    assert [r["id"] for r in f["reports"]] == ["896123"]
    r = f["reports"][0]
    assert r["label"] in ("unknown", "trusted_consistent")  # no rss/route/network: never plain Trusted
    assert f["aircraft"][0]["kind"] == "aircraft" and f["aircraft"][0]["callsign"] == "UAE1"
    assert f["status"]["requests_today"] == 1 and f["status"]["aircraft_in_box"] == 1
    assert len(calls) == 1


def test_adsb_daily_cap_stops_requests():
    clock = FakeClock()
    calls = []
    feed = live.AdsbFeed(fetch=lambda: calls.append(1) or (clock.t, []), clock=clock, cap=3)
    for _ in range(5):
        feed.poll_once()
        clock.t += 1
    assert len(calls) == 3
    assert "daily cap" in feed.status()["error"]


def test_adsb_error_is_reported_not_raised():
    def fetch():
        raise ConnectionError("HTTP 429")

    feed = live.AdsbFeed(fetch=fetch, clock=FakeClock())
    feed.poll_once()
    assert feed.status()["error"] == "HTTP 429"


def test_poll_interval_stays_under_the_free_limit():
    assert 86400 / live.ADSB_POLL_S <= live.ADSB_DAILY_CAP <= 500


# --- endpoint -----------------------------------------------------------------------

def test_api_live_endpoint_and_health():
    feed, clock = sim(attack="jump")
    client = TestClient(create_app(live_mode="sim", attack="jump", feed=feed))
    assert client.get("/api/health").json()["live"] == {"source": "sim", "label": "Live simulation",
                                                       "attack": "jump", "seed": live.SIM_SEED}
    first = client.get("/api/live").json()
    clock.t += 4
    nxt = client.get("/api/live", params={"since": first["now"]}).json()
    assert nxt["reports"] and min(r["t"] for r in nxt["reports"]) > first["now"]


def test_bad_live_config_fails_at_startup():
    with pytest.raises(ValueError):
        create_app(live_mode="sim", attack="nope")
