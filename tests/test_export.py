"""Tests on the exported dashboard data (dashboard/public/data/).

These read the committed JSON, so they run without data/ (which is not in git).
They check the files agree with themselves and with the evaluation's headline;
regenerate with: python scripts/export_dashboard.py results (or replays)
"""

import json
from pathlib import Path

import pytest

from skytrust.checks.network import TOLERANCE_M

DATA = Path(__file__).resolve().parent.parent / "dashboard" / "public" / "data"


@pytest.fixture(scope="module")
def results():
    return json.loads((DATA / "results.json").read_text(encoding="utf-8"))


def test_headline_matches_the_evaluation_summary(results):
    caught = {t["type"]: (t["caught"], t["events"]) for t in results["headline"]["types"]}
    assert caught == {"jump": (24, 24), "drift": (22, 24), "position_only": (21, 24),
                      "clone": (24, 24), "replay": (23, 24), "gps_spoof": (11, 24)}
    fa = results["headline"]["false_alarms"]
    assert (fa["suspicious"], fa["honest_messages"]) == (0, 217_092)


def test_counts_agree_with_the_event_list(results):
    for part in (results["headline"], results["posthoc"]):
        for t in part["types"]:
            evs = [e for e in part["events"] if e["type"] == t["type"]]
            assert len(evs) == t["events"]
            assert sum(e["caught"] for e in evs) == t["caught"]
            assert all(t["per_check"][c] <= t["caught"] for c in t["per_check"])


def test_every_miss_is_listed_with_a_reason(results):
    missed = [e for e in results["headline"]["events"] if not e["caught"]]
    listed = results["misses"]["events"]
    assert {(m["run"], m["attack_id"]) for m in listed} == {(e["run"], e["attack_id"]) for e in missed}
    assert all(m["why"] for m in listed)


def test_size_tolerance_is_the_frozen_network_constant(results):
    network = {"check": "network", "m": TOLERANCE_M}
    for part in (results["headline"], results["posthoc"]):
        for t in part["types"]:
            no_size = t["type"] in ("clone", "replay", "replay_sametime")
            assert t["tolerance"] == (None if no_size else network), t["type"]
    # the GPS-spoof reason is prose that quotes the same number
    why = next(m["why"] for m in results["misses"]["events"] if m["type"] == "gps_spoof")
    assert f"({TOLERANCE_M:.0f} m)" in why


def test_posthoc_is_kept_separate(results):
    post = {t["type"]: t for t in results["posthoc"]["types"]}
    assert post["replay_sametime"]["caught"] == 24 and post["replay_sametime"]["caught_rule_off"] == 10
    assert "replay_sametime" not in {t["type"] for t in results["headline"]["types"]}
    assert results["posthoc"]["false_alarms"]["suspicious"] == 2


def test_typed_in_numbers_name_their_source(results):
    assert results["recovery_test"]["source"].startswith("NOTES.md")
    assert results["aircraft"]["source"].startswith("NOTES.md")
    assert results["misses"]["source_why"].startswith("NOTES.md")


# --- replays (python scripts/export_dashboard.py replays) ------------------------------

MAX_FILE_BYTES = 1_000_000
CHECKS = ["movement", "dynamics", "kinematics", "rss", "route", "network", "timestamp", "duplicate_id"]


def load(rel):
    return json.loads((DATA / rel).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def index():
    return load("replays/index.json")


@pytest.fixture(scope="module")
def replays(index):
    return {i["id"]: load(i["file"]) for i in index}


def test_every_exported_file_is_small():
    files = list(DATA.rglob("*.json"))
    assert len(files) >= 13
    for f in files:
        assert f.stat().st_size < MAX_FILE_BYTES, f"{f.name} is {f.stat().st_size:,} bytes"


def test_the_ten_agreed_replays(index):
    assert [i["id"] for i in index] == ["clean", "jump", "drift", "position_only", "position_only_missed",
                                        "clone", "replay", "replay_sametime", "gps_spoof", "gps_spoof_missed"]
    outcome = {i["id"]: i["outcome"] for i in index}
    assert outcome["clean"] == "clean"
    assert outcome["gps_spoof_missed"] == outcome["position_only_missed"] == "missed"
    assert sum(v == "caught" for v in outcome.values()) == 7
    assert [i["id"] for i in index if i["posthoc"]] == ["replay_sametime"]


def test_reports_are_well_formed(replays):
    labels = {"trusted", "trusted_consistent", "unknown", "suspicious"}
    for r in replays.values():
        ids = {a["id"] for a in r["aircraft"]}
        times = [x["t"] for x in r["reports"]]
        assert times == sorted(times) and 0 <= times[0] and times[-1] <= r["duration_s"]
        assert r["checks"] == CHECKS
        for x in r["reports"]:
            assert x["id"] in ids and x["label"] in labels and len(x["v"]) == len(CHECKS)
            assert x["truth"] in {"honest", "injected", "after_attack"}
            if x["label"] == "suspicious":
                assert "S" in x["v"] and "combined" in x      # a flag always carries its reasons
        for a in r["aircraft"]:
            assert set(a["routes"]) <= set(r["routes"])


def test_the_victim_has_every_reason(replays):
    for r in replays.values():
        if r["attack"]:
            victim = [x for x in r["reports"] if x["id"] == r["attack"]["victim"]]
            assert victim and all(len(x["reasons"]) == len(CHECKS) for x in victim)


def test_outcome_agrees_with_the_reports(replays):
    for r in replays.values():
        flags = [x for x in r["reports"] if x["truth"] == "injected" and x["label"] == "suspicious"]
        if r["attack"] is None:
            assert r["outcome"]["suspicious_reports"] == 0
            continue
        assert r["outcome"]["caught"] == bool(flags)
        kinds = {e["kind"] for e in r["events"]}
        assert {"attack_start", "attack_end"} <= kinds
        if flags:
            assert round(flags[0]["t"] - r["attack"]["start"], 1) == r["outcome"]["delay_s"]
            assert "first_caught" in kinds
        else:
            assert r["outcome"]["why"]
            # a miss has no attack episode: any flag there is the real drone after the attack
            assert all(e["truth"] == "after_attack" for e in r["episodes"])


def test_map_layers():
    m = load("map.json")
    assert {r["id"] for r in m["receivers"]} == {"RX1", "RX2", "RX3", "RX4", "RX5"}
    assert {z["name"] for z in m["no_fly_zones"]} == {"DXB", "DWC"}
    assert set(m["labels"]) == {"trusted", "trusted_consistent", "unknown", "suspicious"}
