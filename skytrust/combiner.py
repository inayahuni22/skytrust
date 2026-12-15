"""
Verdict combiner: turns the checks' verdicts into one label per aircraft.

For every report, all checks run and each says OK / UNKNOWN / SUSPICIOUS.
The combiner reduces those to one label:

  SUSPICIOUS   any check is SUSPICIOUS. Each check is tuned to (near) zero false
               alarms on its own and they catch different attacks (e.g. 5
               velocity drifts only the RSS check sees), so requiring two to
               agree would throw real detections away.
  TRUSTED      none suspicious, at least 2 checks OK, AND an independent source
               (rss, or the simulated Remote ID feed when it exists) is among
               them. Independent = evidence the sender doesn't control.
  TRUSTED (consistent, not independently verified)
               none suspicious, at least 2 checks OK, but no independent source
               OK. The report is self-consistent and physically possible, but a
               careful attacker could produce that. Live aircraft land here:
               free feeds have no per-receiver signal strength.
  UNKNOWN      otherwise: not enough evidence either way.

Per aircraft over time: the label is the latest report's label. No report for
60 s -> UNKNOWN ("lost contact"). The combiner adds no hold of its own; the
checks have theirs (movement's 60 s sticky window, RSS's frozen baseline).

Not here yet: deciding which side of a discontinuity is the real aircraft
(NOTES.md, 2026-12-12). Until then, the real track is still flagged for a while
when an attack ends.
"""

from dataclasses import dataclass, field
from enum import Enum

from skytrust.checks.dynamics import DynamicsCheck
from skytrust.checks.kinematics import KinematicsCheck
from skytrust.checks.movement import MovementCheck
from skytrust.checks.result import Verdict
from skytrust.checks.route import RouteCheck
from skytrust.checks.rss import RssCheck
from skytrust.checks.util import is_missing

INDEPENDENT_CHECKS = {"rss", "remote_id"}   # evidence the sender does not control
MIN_OK = 2
LOST_CONTACT_S = 60.0


class Label(str, Enum):
    TRUSTED = "trusted"
    CONSISTENT = "trusted_consistent"       # shown as "Trusted (consistent, not independently verified)"
    UNKNOWN = "unknown"
    SUSPICIOUS = "suspicious"


DISPLAY = {
    Label.TRUSTED: "Trusted",
    Label.CONSISTENT: "Trusted (consistent, not independently verified)",
    Label.UNKNOWN: "Unknown",
    Label.SUSPICIOUS: "Suspicious",
}


@dataclass
class Decision:
    label: Label
    reasons: list                     # plain-English lines, "check: reason"
    results: dict = field(default_factory=dict)    # check name -> CheckResult
    time: float = None

    @property
    def display(self):
        return DISPLAY[self.label]


def combine(results):
    """One label from a {check name: CheckResult} dict (a single report)."""
    by = {v: [r for r in results.values() if r.verdict == v] for v in Verdict}
    if by[Verdict.SUSPICIOUS]:
        return Label.SUSPICIOUS, [f"{r.check}: {r.reason}" for r in by[Verdict.SUSPICIOUS]]
    ok = by[Verdict.OK]
    if len(ok) >= MIN_OK:
        names = [r.check for r in ok]
        independent = [n for n in names if n in INDEPENDENT_CHECKS]
        if independent:
            return Label.TRUSTED, [f"consistent: {', '.join(names)}; independently confirmed by "
                                   f"{', '.join(independent)}"]
        return Label.CONSISTENT, [f"consistent: {', '.join(names)}; no independent source to confirm"]
    return Label.UNKNOWN, ([f"only {len(ok)} check(s) OK, need {MIN_OK}"]
                           + [f"{r.check}: {r.reason}" for r in by[Verdict.UNKNOWN]])


def _report_time(report):
    for key in ("time", "last_contact", "time_position"):
        if not is_missing(report.get(key)):
            return float(report[key])
    return None


class Combiner:
    """Runs every check on each report (in time order) and keeps a label per aircraft."""

    def __init__(self, routes=None, rss_config=None):
        self.checks = [MovementCheck(), DynamicsCheck(), KinematicsCheck(),
                       RssCheck(rss_config), RouteCheck(routes or {})]
        self.latest = {}              # icao24 -> Decision

    def process(self, report):
        results = {}
        for check in self.checks:
            r = check.check(report)
            results[r.check] = r
        label, reasons = combine(results)
        decision = Decision(label, reasons, results, _report_time(report))
        self.latest[report.get("icao24")] = decision
        return decision

    def status(self, icao, now):
        """The aircraft's current label at time `now`."""
        d = self.latest.get(icao)
        if d is None:
            return Decision(Label.UNKNOWN, ["never seen"])
        if d.time is not None and now - d.time > LOST_CONTACT_S:
            return Decision(Label.UNKNOWN, [f"lost contact: no report for {now - d.time:.0f} s"],
                            d.results, d.time)
        return d
