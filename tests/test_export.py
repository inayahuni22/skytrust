"""Tests on the exported dashboard data (dashboard/public/data/).

These read the committed JSON, so they run without data/ (which is not in git).
They check the files agree with themselves and with the evaluation's headline;
regenerate with: python scripts/export_dashboard.py results
"""

import json
from pathlib import Path

import pytest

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


def test_posthoc_is_kept_separate(results):
    post = {t["type"]: t for t in results["posthoc"]["types"]}
    assert post["replay_sametime"]["caught"] == 24 and post["replay_sametime"]["caught_rule_off"] == 10
    assert "replay_sametime" not in {t["type"] for t in results["headline"]["types"]}
    assert results["posthoc"]["false_alarms"]["suspicious"] == 2


def test_typed_in_numbers_name_their_source(results):
    assert results["recovery_test"]["source"].startswith("NOTES.md")
    assert results["aircraft"]["source"].startswith("NOTES.md")
    assert results["misses"]["source_why"].startswith("NOTES.md")
