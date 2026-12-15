"""
Independent-source check: does the measured signal strength (rss) fit the claim?

Question: is this report's signal coming from the same transmitter as the
aircraft's earlier reports, at the distance it claims?

The aircraft claims a position; our receiver MEASURES the signal strength. An
attacker can type any position into a message, but the strength of the signal
our receiver sees depends on where their transmitter really is and how much
power it uses. See rss_model.py for the curve (rss falls with log10 distance).

How it works, per aircraft:
  1. residual = measured rss - rss the curve expects at the claimed distance.
     A real aircraft has its own constant offset (transponder power, antenna),
     so the residual itself is not judged, only how it CHANGES.
  2. baseline = median residual of the aircraft's own reports in the last 60 s
     (needs 3 reports). shift = residual - baseline.
  3. |shift| > 5.5 dB on 2 reports in a row, in the same direction -> SUSPICIOUS.
     One report over is "waiting for confirmation" (UNKNOWN).
  4. Frozen baseline: when a shift starts, the baseline is frozen at its pre-shift
     value and reports that are over the tolerance are NOT added to it. Otherwise
     a sustained attack would become its own baseline within 60 s and look clean.
     The freeze ends when the signal returns to its old level, or after 300 s:
     then the new level is accepted as the baseline (a real change, or an attacker
     who kept it up for 5 minutes; either way we stop flagging, as with the
     movement check's sticky window).

Where the numbers come from (evaluation/fit_receiver_rss.py, legit half A only):
  receiver 40.672 N, 73.398 W; curve rss = -17.13 * log10(d) - 4.36;
  2-in-a-row shift p99.9 3.44 dB x 1.5 -> 5.5 dB.

What it cannot do:
  - A transmitter that changes its power gradually (under ~5.5 dB per minute) is
    absorbed into the baseline. An attacker controlling transmit power can make
    any rss they like at one receiver.
  - A ghost (a new ID) has no honest baseline: its own fake level IS its baseline.
    The "does rss follow distance along the track" sub-check was tried and
    dropped: with this data's noise it cannot tell a flat signal from honest
    traffic (see NOTES.md).
  - Low and close to the receiver the free-space curve breaks (ground
    reflections, antenna pattern). The optional near-ground gate returns UNKNOWN
    there; it is OFF by default because it was chosen after seeing half B.

Missing evidence = UNKNOWN: no rss (all live feeds), invalid rss, on the ground,
no position/altitude, or a position more than 15 s older than the signal.
"""

import statistics
from collections import deque

from skytrust.checks import rss_model
from skytrust.checks.result import CheckResult, Verdict
from skytrust.checks.util import is_missing

CHECK_NAME = "rss"

CONFIG = {
    # Receiver and curve: fitted on legit half A of the Mendeley dataset
    "receiver_lat": 40.672,
    "receiver_lon": -73.398,
    "receiver_alt_m": 0.0,
    "slope": -17.13,              # dB per decade of distance (free space: -20)
    "intercept": -4.36,
    # Step test
    "step_tol_db": 5.5,           # split-half: p99.9 x 1.5, rounded up to 0.5 dB
    "persistence": 2,             # reports in a row over the tolerance
    "baseline_s": 60.0,           # baseline = own residuals over the last 60 s
    "min_baseline": 3,
    "freeze_max_s": 300.0,        # after this a sustained new level is accepted
    "max_position_age_s": 15.0,   # one missed 10 s position update + rounding
    # Near-ground gate. POST-HOC: chosen after seeing half B (4 slow aircraft
    # below 600 m, 2-17 km from the receiver). Off by default.
    "near_ground_gate": False,
    "near_ground_alt_m": 1000.0,
    "near_ground_range_m": 20_000.0,
}


def _num(value):
    return None if is_missing(value) else float(value)


def _on_ground(value):
    return value is True or str(value).lower() == "true"


class RssCheck:
    """Stateful check: feed it reports in time order, one call per report."""

    def __init__(self, config=None):
        self.cfg = {**CONFIG, **(config or {})}
        self.history = {}       # icao24 -> deque of (t, residual), accepted reports only
        self.frozen = {}        # icao24 -> (freeze start time, frozen baseline)
        self.strikes = {}       # icao24 -> (reports in a row over, direction +1/-1)
        self.last_rss = {}
        self.last_time = {}
        self.last_result = {}

    def check(self, report):
        icao = report.get("icao24")
        result = self._judge(icao, report)
        self.last_result[icao] = result
        return result

    def _reset(self, icao):
        self.history.pop(icao, None)
        self.frozen.pop(icao, None)
        self.strikes.pop(icao, None)

    def _judge(self, icao, report):
        cfg = self.cfg
        rss = _num(report.get("rss"))
        if rss is None:
            return self._result(Verdict.UNKNOWN, "no receiver signal measurement")
        if not rss_model.is_valid_rss(rss):
            return self._result(Verdict.UNKNOWN, f"signal strength {rss:.1f} dB is not a valid measurement")
        receiver = report.get("receiver_id")
        if isinstance(receiver, str) and receiver:
            # Measured by a named receiver we have no signal model for: not comparable
            return self._result(Verdict.UNKNOWN, f"no signal model for receiver {receiver}")

        # Receive time: the dataset's 'time', else when the latest message arrived
        t = _num(report.get("time"))
        if t is None:
            t = _num(report.get("last_contact"))
        if t is None:
            return self._result(Verdict.UNKNOWN, "report time missing")

        if rss == self.last_rss.get(icao):
            # The same value re-sent: not a new measurement, keep the earlier verdict
            return self.last_result.get(icao) or self._result(Verdict.UNKNOWN, "repeated signal value")
        self.last_rss[icao] = rss
        if icao in self.last_time and t <= self.last_time[icao]:
            return self._result(Verdict.UNKNOWN, "report time did not increase (see timestamp check)")
        self.last_time[icao] = t

        if _on_ground(report.get("on_ground")):
            self._reset(icao)
            return self._result(Verdict.UNKNOWN, "on the ground: signal reflections, not compared")

        lat, lon = _num(report.get("latitude")), _num(report.get("longitude"))
        alt = _num(report.get("geo_altitude", report.get("geoaltitude")))
        if alt is None:
            alt = _num(report.get("baro_altitude", report.get("baroaltitude")))
        if None in (lat, lon, alt):
            return self._result(Verdict.UNKNOWN, "position or altitude missing")

        t_pos = _num(report.get("time_position"))
        if t_pos is None or t - t_pos > cfg["max_position_age_s"]:
            age = "unknown" if t_pos is None else f"{t - t_pos:.0f} s"
            return self._result(Verdict.UNKNOWN,
                                f"position age {age}: too old to compare with a fresh signal")

        # 1. Residual against the curve
        dist = float(rss_model.slant_range_m(lat, lon, alt, cfg["receiver_lat"],
                                             cfg["receiver_lon"], cfg["receiver_alt_m"]))
        expected = float(rss_model.expected_rss(dist, cfg["slope"], cfg["intercept"]))
        residual = rss - expected
        evidence = {"rss_db": rss, "distance_km": round(dist / 1000, 1),
                    "expected_rss_db": round(expected, 1), "residual_db": round(residual, 1)}

        hist = self.history.setdefault(icao, deque())

        if cfg["near_ground_gate"]:
            ground_range = float(rss_model.slant_range_m(lat, lon, 0.0, cfg["receiver_lat"],
                                                         cfg["receiver_lon"], 0.0))
            if alt < cfg["near_ground_alt_m"] and ground_range < cfg["near_ground_range_m"]:
                # Keep the baseline current (so it is right when the aircraft leaves
                # the zone) but don't judge: the free-space curve is unreliable here.
                hist.append((t, residual))
                self.frozen.pop(icao, None)
                self.strikes.pop(icao, None)
                return self._result(Verdict.UNKNOWN,
                                    f"low ({alt:.0f} m) and {ground_range / 1000:.0f} km from the receiver: "
                                    "signal model unreliable here", evidence)

        # 2. Baseline: frozen value during a shift, else the last 60 s of own reports
        frozen = self.frozen.get(icao)
        if frozen:
            freeze_t, baseline = frozen
        else:
            while hist and hist[0][0] < t - cfg["baseline_s"]:
                hist.popleft()
            if len(hist) < cfg["min_baseline"]:
                hist.append((t, residual))
                return self._result(Verdict.UNKNOWN,
                                    f"building this aircraft's signal baseline ({len(hist) - 1} of "
                                    f"{cfg['min_baseline']} reports in the last {cfg['baseline_s']:.0f} s)",
                                    evidence)
            baseline = statistics.median(r for _, r in hist)

        shift = residual - baseline
        tol = cfg["step_tol_db"]
        evidence.update({"baseline_db": round(baseline, 1), "shift_db": round(shift, 1), "step_tol_db": tol})

        # 3. Within tolerance: normal, and any freeze ends (back at its own level)
        if abs(shift) <= tol:
            hist.append((t, residual))
            self.frozen.pop(icao, None)
            self.strikes.pop(icao, None)
            return self._result(Verdict.OK, f"signal {shift:+.1f} dB from this aircraft's own recent level",
                                evidence)

        # Over the tolerance
        if frozen and t - freeze_t > cfg["freeze_max_s"]:
            # Kept up for 5 minutes: accept the new level as the baseline
            self._reset(icao)
            self.history[icao] = deque([(t, residual)])
            return self._result(Verdict.UNKNOWN,
                                f"signal stayed {shift:+.1f} dB off for over {cfg['freeze_max_s']:.0f} s; "
                                "accepted as the new baseline", evidence)
        if not frozen:
            self.frozen[icao] = (t, baseline)
            freeze_t = t
        evidence["frozen_since"] = freeze_t

        direction = 1 if shift > 0 else -1
        count, prev_dir = self.strikes.get(icao, (0, 0))
        count = count + 1 if prev_dir == direction else 1
        self.strikes[icao] = (count, direction)
        evidence["strikes"] = count

        what = "stronger" if shift > 0 else "weaker"
        if count >= cfg["persistence"]:
            return self._result(Verdict.SUSPICIOUS,
                                f"signal {abs(shift):.1f} dB {what} than this aircraft's own level before "
                                f"t={freeze_t:.0f} ({count} reports in a row, tolerance {tol} dB): "
                                "a different transmitter or a different position", evidence)
        return self._result(Verdict.UNKNOWN,
                            f"signal {abs(shift):.1f} dB {what} than usual, waiting for confirmation", evidence)

    @staticmethod
    def _result(verdict, reason, evidence=None):
        return CheckResult(CHECK_NAME, verdict, reason, evidence or {})
