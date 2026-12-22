"""Tests for the dashboard JSON format (skytrust/serialize.py)."""

from skytrust.checks.result import CheckResult, Verdict
from skytrust.combiner import Decision, Label
from skytrust.serialize import CHECKS, alert_episodes, report_entry, severity, verdict_code

OK, UNK, SUS = Verdict.OK, Verdict.UNKNOWN, Verdict.SUSPICIOUS


def results(**special):
    """All 8 checks OK except the ones given."""
    return {c: CheckResult(c, special.get(c, OK), f"{c} says {special.get(c, OK).value}") for c in CHECKS}


REPORT = {"time": 1000.04, "icao24": "~d00001", "latitude": 25.1234567, "longitude": 55.2345678,
          "geo_altitude": 60.4}


def test_verdict_code_is_one_letter_per_check_in_order():
    assert verdict_code(results(rss=UNK, network=SUS)) == "OOOUOSOO"


def test_severity_rule():
    assert severity([]) is None
    assert severity(["movement"]) == "medium"            # one self-consistency check
    assert severity(["network"]) == "high"               # independent source
    assert severity(["movement", "route"]) == "high"     # two checks agree


def test_report_entry_compact_keeps_only_non_ok_reasons():
    d = Decision(Label.TRUSTED, ["consistent: ..."], results(rss=UNK), 1000.04)
    e = report_entry(REPORT, d, t0=900.0)
    assert e["t"] == 100.0 and e["lat"] == 25.12346 and e["lon"] == 55.23457 and e["alt"] == 60
    assert e["reasons"] == {"rss": "rss says unknown"}
    assert "combined" not in e        # Trusted: readable from v
    assert "truth" not in e           # live data carries no ground truth


def test_report_entry_full_has_every_reason_and_truth():
    d = Decision(Label.SUSPICIOUS, ["movement: jump"], results(movement=SUS), 1000.0)
    e = report_entry(REPORT, d, t0=1000.0, full=True, truth="injected")
    assert list(e["reasons"]) == CHECKS
    assert e["combined"] == "movement: jump" and e["truth"] == "injected"


def test_missing_altitude_is_null():
    d = Decision(Label.UNKNOWN, ["x"], results(), 0)
    assert report_entry({**REPORT, "geo_altitude": float("nan")}, d, t0=0)["alt"] is None


def entry(t, label, v="OOOOOOOO", id_="a", truth=None):
    e = {"t": t, "id": id_, "label": label, "v": v}
    if truth:
        e["truth"] = truth
    return e


def test_episodes_group_flags_within_the_gap():
    es = [entry(0, "trusted"), entry(2, "suspicious", "SOOOOOOO", truth="injected"),
          entry(3, "trusted", truth="honest"),                       # alternating real message
          entry(4, "suspicious", "SOOOOOOS", truth="injected"),
          entry(30, "suspicious", "SOOOOOOO", truth="after_attack")]  # > 10 s later: new episode
    eps = alert_episodes(es)
    assert len(eps) == 2
    first, second = eps
    assert (first["start"], first["end"], first["reports"]) == (2, 4, 2)
    assert first["onset_checks"] == ["movement"]
    assert first["checks"] == ["movement", "duplicate_id"]
    assert first["severity"] == "high" and first["truth"] == "attack"
    assert second["truth"] == "after_attack" and second["severity"] == "medium"


def test_episodes_are_per_id_and_honest_only_is_a_false_alarm():
    eps = alert_episodes([entry(0, "suspicious", "OOOSOOOO", "a", "honest"),
                          entry(1, "suspicious", "SOOOOOOO", "b")])
    assert [e["id"] for e in eps] == ["a", "b"]
    assert eps[0]["truth"] == "false_alarm" and eps[0]["severity"] == "high"
    assert "truth" not in eps[1]


def test_unknown_is_never_an_episode():
    assert alert_episodes([entry(0, "unknown", "UUUUUUUU")]) == []


def test_read_export_checks_the_schema(tmp_path):
    import json

    import pytest

    from skytrust.serialize import SCHEMA, SchemaMismatch, read_export
    (tmp_path / "ok.json").write_text(json.dumps({"schema": SCHEMA, "x": 1}), encoding="utf-8")
    (tmp_path / "old.json").write_text(json.dumps({"schema": SCHEMA + 1}), encoding="utf-8")
    (tmp_path / "list.json").write_text("[1, 2]", encoding="utf-8")    # lists carry no schema
    assert read_export("ok.json", tmp_path)["x"] == 1
    assert read_export("list.json", tmp_path) == [1, 2]
    with pytest.raises(SchemaMismatch):
        read_export("old.json", tmp_path)
    with pytest.raises(FileNotFoundError):
        read_export("missing.json", tmp_path)
