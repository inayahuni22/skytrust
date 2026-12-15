"""Tests for the verdict combiner (skytrust/combiner.py)."""

from skytrust.combiner import Combiner, Label, combine
from skytrust.checks.result import CheckResult, Verdict

OK, UNK, SUS = Verdict.OK, Verdict.UNKNOWN, Verdict.SUSPICIOUS


def results(**verdicts):
    return {name: CheckResult(name, v, f"{name} says {v.value}") for name, v in verdicts.items()}


def test_any_suspicious_wins():
    label, reasons = combine(results(movement=OK, dynamics=OK, kinematics=OK, rss=SUS, route=UNK))
    assert label == Label.SUSPICIOUS
    assert reasons == ["rss: rss says suspicious"]


def test_trusted_needs_an_independent_source():
    label, reasons = combine(results(movement=OK, dynamics=OK, rss=OK, kinematics=UNK))
    assert label == Label.TRUSTED
    assert "independently confirmed by rss" in reasons[0]


def test_consistent_without_independent_source():
    label, reasons = combine(results(movement=OK, dynamics=OK, kinematics=OK, rss=UNK, route=UNK))
    assert label == Label.CONSISTENT
    assert "no independent source" in reasons[0]


def test_independent_source_alone_is_not_enough():
    # rss OK but nothing else: fewer than 2 checks OK
    label, _ = combine(results(movement=UNK, dynamics=UNK, rss=OK))
    assert label == Label.UNKNOWN


def test_too_little_evidence_is_unknown_with_reasons():
    label, reasons = combine(results(movement=OK, dynamics=UNK, rss=UNK))
    assert label == Label.UNKNOWN
    assert reasons[0] == "only 1 check(s) OK, need 2"
    assert "rss: rss says unknown" in reasons


def aircraft(t, east_km):
    """A steady airliner flying east at 200 m/s, reporting every 10 s (no rss: like live feeds)."""
    return {"icao24": "896123", "time": t, "time_position": t, "last_contact": t,
            "latitude": 25.0, "longitude": 55.0 + east_km / 100.9, "geoaltitude": 10000,
            "velocity": 200.0, "true_track": 90.0, "on_ground": False, "source": "adsb.lol"}


def test_live_aircraft_is_consistent_and_loses_contact():
    comb = Combiner()
    decisions = [comb.process(aircraft(t, 0.2 * t)) for t in range(0, 70, 10)]
    assert decisions[0].label == Label.UNKNOWN                     # first report: nothing to compare
    assert decisions[-1].label == Label.CONSISTENT                 # no rss -> not independently verified
    assert decisions[-1].display == "Trusted (consistent, not independently verified)"
    assert comb.status("896123", 65).label == Label.CONSISTENT
    lost = comb.status("896123", 60 + 61)
    assert lost.label == Label.UNKNOWN and "lost contact" in lost.reasons[0]
    assert comb.status("abcdef", 0).label == Label.UNKNOWN


def test_jump_makes_the_aircraft_suspicious():
    comb = Combiner()
    for t in range(0, 40, 10):
        comb.process(aircraft(t, 0.2 * t))
    d = comb.process(aircraft(40, 50.0))                           # 42 km in 10 s
    assert d.label == Label.SUSPICIOUS
    assert any(r.startswith("movement:") for r in d.reasons)
