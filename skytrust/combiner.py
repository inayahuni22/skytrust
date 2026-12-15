"""
Verdict combiner: turns the checks' verdicts into one label per aircraft.

For every report, all checks run and each says OK / UNKNOWN / SUSPICIOUS.
The combiner reduces those to one label:

  SUSPICIOUS   any check is SUSPICIOUS. Each check is tuned to (near) zero false
               alarms on its own and they catch different attacks (e.g. 5
               velocity drifts only the RSS check sees), so requiring two to
               agree would throw real detections away.
  TRUSTED      none suspicious, at least 2 checks OK, AND an independent source
               (rss, or the simulated network position) is among them. Independent = evidence the sender doesn't control.
  TRUSTED (consistent, not independently verified)
               none suspicious, at least 2 checks OK, but no independent source
               OK. The report is self-consistent and physically possible, but a
               careful attacker could produce that. Live aircraft land here:
               free feeds have no per-receiver signal strength.
  UNKNOWN      otherwise: not enough evidence either way.

Per aircraft over time: the label is the latest report's label. No report for
60 s -> UNKNOWN ("lost contact"). The combiner adds no hold of its own; the
checks have theirs (movement's 60 s sticky window, RSS's frozen baseline).

Which side is real (NOTES.md, 2026-12-12): every check also flags the REAL
aircraft when an attack ends, because the return from the fake track is itself
a jump. So:
  1. When an aircraft turns suspicious at T1, an EPISODE opens; its anchor is the
     last non-suspicious report before T1. While it is open the anchor is not
     updated (mid-attack reports may look fine but be fake).
  2. Each later report is tested: does it continue the anchor track? (position,
     speed and signal; all available tests must pass, see recovery.py)
  3. If it does, and no RSS or route flag is up, the episode closes: an episode
     record says "reports from T1 to T2 were not this aircraft", and this
     report's movement/dynamics/kinematics flags are DISCOUNTED (they are the
     jump back). RSS and route flags are never discounted.
  4. Recovering: the next reports keep being discounted while each continues
     the previous recovered report's track, until the episode cap passes.
  5. Episodes expire at the cap (aircraft 30 s, drones 120 s): nothing cleared.
Past decisions are never rewritten; the episode record is separate.

OFF BY DEFAULT (recovery=False). On the Mendeley stream it cleared 0 of the 339
real-track rows (every real return comes after the 30 s aircraft cap) and
wrongly cleared 12 attack rows: in its first 10-30 s a velocity attack is still
on the real track, so "back on track" discounted the very flag that caught it.
See NOTES.md.
"""

from dataclasses import dataclass, field
from enum import Enum

from skytrust.checks.duplicate_id import DuplicateIdCheck
from skytrust.checks.dynamics import DynamicsCheck
from skytrust.checks.kinematics import KinematicsCheck
from skytrust.checks.movement import MovementCheck
from skytrust.checks.network import NetworkCheck
from skytrust.checks.result import Verdict
from skytrust.checks.route import RouteCheck
from skytrust.checks.rss import RssCheck
from skytrust.checks.timestamp import TimestampCheck
from skytrust.checks.util import is_missing
from skytrust.recovery import MAX_AGE_S, continues, departs, snapshot

INDEPENDENT_CHECKS = {"rss", "network"}     # evidence the sender does not control
# (Remote ID is the drone's OWN claim, not independent: see skytrust/sim/radio.py)
TRANSITION_CHECKS = {"movement", "dynamics", "kinematics"}   # may be discounted after a return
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
    discounted: list = field(default_factory=list)  # checks whose flags were set aside
    episode: dict = None              # episode record closed by this report, if any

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
    """Runs every check on each report (in ARRIVAL order) and keeps a label per aircraft.
    Timestamp and duplicate-ID flags are never discounted by recovery (not transition checks)."""

    def __init__(self, routes=None, rss_config=None, network=(), recovery=False, departure_rule=False):
        self.checks = [MovementCheck(), DynamicsCheck(), KinematicsCheck(),
                       RssCheck(rss_config), RouteCheck(routes or {}), NetworkCheck(network),
                       TimestampCheck(), DuplicateIdCheck()]
        self.recovery = recovery
        self.departure_rule = departure_rule   # pre-registered: a return needs a departure first
        self.latest = {}              # icao24 -> Decision
        self.last_good = {}           # icao24 -> Snapshot of the last non-suspicious report
        self.open = {}                # icao24 -> open episode (dict)
        self.recovering = {}          # icao24 -> {"ref": Snapshot, "since": t, "episode": record}
        self.episodes = []            # all episode records (closed or expired)

    def process(self, report):
        icao = report.get("icao24")
        results = {}
        for check in self.checks:
            r = check.check(report)
            results[r.check] = r
        label, reasons = combine(results)
        decision = Decision(label, reasons, results, _report_time(report))
        if self.recovery:
            self._which_side(icao, snapshot(report, results, decision.time), decision)
        self.latest[icao] = decision
        return decision

    # -- which side is real ------------------------------------------------------

    def _which_side(self, icao, snap, decision):
        flagged = {r.check for r in decision.results.values() if r.verdict == Verdict.SUSPICIOUS}
        blocked = bool(flagged - TRANSITION_CHECKS)        # rss or route flag: never cleared
        ep, rec = self.open.get(icao), self.recovering.get(icao)

        # Expire what is past its cap. Measured on the receive clock: position times
        # can stand still (stale positions) while new messages keep arriving.
        now = snap.rx
        if ep and now is not None and now - ep["anchor"].rx > MAX_AGE_S[ep["anchor"].vehicle]:
            ep.update(status="expired", end=None)
            self.episodes.append(ep)
            del self.open[icao]
            ep = None
        if rec and now is not None and now - rec["since"] > MAX_AGE_S[rec["ref"].vehicle]:
            del self.recovering[icao]
            rec = None

        if rec:
            ok, detail = continues(rec["ref"], snap)     # a stale position fails: no new evidence
            if ok and not blocked:
                rec["ref"] = snap
                self._discount(decision, flagged, rec["episode"], detail)
            else:
                del self.recovering[icao]
        elif ep:
            ok, detail = continues(ep["anchor"], snap)
            if self.departure_rule and not ep["seen_off"]:
                ok = False          # nothing seen off the anchor track yet: can't tell which side is real
            if ok and not blocked:
                del self.open[icao]
                ep.update(status="closed", end=snap.t,
                          summary=f"reports from t={ep['start']:.0f} to t={snap.t:.0f} were not this "
                                  f"aircraft: it returned to the track it had before ({detail})")
                self.episodes.append(ep)
                self.recovering[icao] = {"ref": snap, "since": now, "episode": ep}
                decision.episode = ep
                self._discount(decision, flagged, ep, detail)
            else:
                ep["reports"] += 1
                ep["seen_off"] = ep["seen_off"] or departs(ep["anchor"], snap)

        if decision.label == Label.SUSPICIOUS:
            anchor = self.last_good.get(icao)
            fresh = (anchor is not None and now is not None and anchor.rx is not None
                     and now - anchor.rx <= MAX_AGE_S[anchor.vehicle])
            if icao not in self.open and icao not in self.recovering and fresh:
                # (an anchor already past the cap could never be returned to: no episode)
                self.open[icao] = {"icao24": icao, "anchor": self.last_good[icao], "start": snap.t,
                                   "onset_checks": sorted(flagged), "reports": 1, "status": "open",
                                   "seen_off": departs(self.last_good[icao], snap)}
        elif icao not in self.open:
            self.last_good[icao] = snap

    @staticmethod
    def _discount(decision, flagged, episode, detail):
        """Set aside movement/dynamics/kinematics flags: they are the jump back."""
        gone = sorted(flagged & TRANSITION_CHECKS)
        if not gone:
            return
        rest = {k: r for k, r in decision.results.items() if k not in gone}
        label, reasons = combine(rest)
        decision.label = label
        decision.discounted = gone
        decision.reasons = ([f"returned to the track it had before t={episode['start']:.0f} ({detail}); "
                             f"set aside {', '.join(gone)}: the jump back from the anomalous segment"]
                            + reasons)

    def status(self, icao, now):
        """The aircraft's current label at time `now`."""
        d = self.latest.get(icao)
        if d is None:
            return Decision(Label.UNKNOWN, ["never seen"])
        if d.time is not None and now - d.time > LOST_CONTACT_S:
            return Decision(Label.UNKNOWN, [f"lost contact: no report for {now - d.time:.0f} s"],
                            d.results, d.time)
        return d
