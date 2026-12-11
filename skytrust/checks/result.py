"""
The result format shared by every check.

Every check answers one question about one position report and returns:
  - check:    which check produced it (e.g. "movement")
  - verdict:  OK / UNKNOWN / SUSPICIOUS
  - reason:   one plain-English sentence a human can read on the dashboard
  - evidence: the numbers behind the verdict (distances, times, limits...),
              so every decision can be explained and audited

Note: OK from one check does not make an aircraft "Trusted". The overall label
comes later from combining all checks. Missing evidence = UNKNOWN, never SUSPICIOUS.
"""

from dataclasses import dataclass, field
from enum import Enum


class Verdict(str, Enum):
    OK = "ok"                    # check ran and found nothing wrong
    UNKNOWN = "unknown"          # not enough evidence to judge
    SUSPICIOUS = "suspicious"    # evidence that the report is not believable


@dataclass
class CheckResult:
    check: str
    verdict: Verdict
    reason: str
    evidence: dict = field(default_factory=dict)

    def to_dict(self):
        """Flat dict, handy for CSVs, pandas and the API."""
        return {"check": self.check, "verdict": self.verdict.value,
                "reason": self.reason, **self.evidence}
