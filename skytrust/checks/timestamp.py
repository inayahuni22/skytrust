"""
Timestamp / replay check.

Question: is this message new, or an old one sent again?

Three tests per message (per ID):
  1. MESSAGE AGE: arrival time - the message's own timestamp (last_contact,
     else time_position). Too old = a replay with its old timestamp kept; too
     far in the FUTURE = a forged clock.
  2. TIME ORDER: the message's position time goes backwards compared with the
     newest position time already seen for this ID, by more than a tolerance.
     POST-HOC (added after the drone attack evaluation, NOTES.md): also fails
     when the position time EQUALS the newest but the position differs by more
     than the movement check's noise allowance (15 m drones, 300 m aircraft):
     two different positions can't share one timestamp. Without this, a replay
     stamped with a live message's exact timestamp passed every check.
     Only messages that pass test 1 can move "newest" forward, so one forged
     future timestamp can't make every honest message after it look old.
  3. CONTENT REPEAT: a message with a NEW position time whose exact content
     (position, altitude, speed, heading) equals an EARLIER message of this ID
     from the last 15 minutes (other than the most recent one). With honest GPS
     noise an exact copy of an older message practically never happens: it is
     the replay signature, and it catches replays re-stamped to "now".
     Not tested, verdict UNKNOWN:
       - slow or stationary messages (on the ground, or speed < 1 m/s): a
         hovering drone or a parked aircraft can honestly repeat itself;
       - missing position/speed/heading.
     A message whose position time is NOT new is the feed re-sending its latest
     position (aircraft feeds do this; the other fields may flip between values
     seen before), so it is not tested either. Old-stamped replays land here
     and are left to tests 1-2.

Verdict:
  content repeat               -> SUSPICIOUS straight away (one exact copy of
                                  an old message is already strong evidence)
  tests 1-2: 2 failing messages within 30 s -> SUSPICIOUS
     (not "2 in a row": a replay is INTERLEAVED with the live messages, so
     every other message passes; counting in a row would never trigger)
  no timestamp                 -> UNKNOWN

Thresholds (NOTES.md, "Timestamp check"): from honest half A only; where honest
data never fails (p99.9 = 0) a stated floor is used, as for the drone speed
floor in the kinematics check.
"""

from collections import deque

from skytrust.checks.movement import LIMITS as MOVEMENT_LIMITS, haversine_m
from skytrust.checks.result import CheckResult, Verdict
from skytrust.checks.util import is_missing, vehicle_class

CHECK_NAME = "timestamp"

# Per vehicle class, seconds. See NOTES.md for each number's origin.
LIMITS = {
    #            message too old | stamped in the future | position time backwards
    "aircraft": {"max_age_s": 450.0, "max_future_s": 2.0, "max_backwards_s": 2.0},
    "drone":    {"max_age_s": 2.0,   "max_future_s": 2.0, "max_backwards_s": 2.0},
}

SAME_TIME_CONFLICT = True  # post-hoc rule (see test 2); switchable only to measure its effect

MEMORY_S = 900.0          # content repeat: remember 15 minutes of messages
SLOW_MS = 1.0             # slower than this (or on the ground): content test not applied
CONFIRM_COUNT = 2         # tests 1-2: this many failing messages ...
CONFIRM_WINDOW_S = 30.0   # ... within this many seconds -> SUSPICIOUS

ARRIVAL_KEYS = ("time", "poll_time", "api_time")      # when WE received it
ALTITUDE_KEYS = ("baro_altitude", "baroaltitude", "geo_altitude", "geoaltitude")


def _num(value):
    return None if is_missing(value) else float(value)


def arrival_time(report):
    """When the message reached us (receiver/poll clock), not what it claims."""
    for key in ARRIVAL_KEYS:
        if not is_missing(report.get(key)):
            return float(report[key])
    return None


def claimed_time(report):
    """The message's own timestamp: last_contact, else the position time."""
    for key in ("last_contact", "time_position"):
        if not is_missing(report.get(key)):
            return float(report[key])
    return None


def is_slow(report):
    on_ground = report.get("on_ground")
    if on_ground is True or str(on_ground).strip().upper() == "TRUE":
        return True
    speed = _num(report.get("velocity"))
    return speed is not None and speed < SLOW_MS


def content_key(report):
    """Exact message content, or None if position, speed or heading is missing."""
    lat, lon = _num(report.get("latitude")), _num(report.get("longitude"))
    speed, track = _num(report.get("velocity")), _num(report.get("true_track"))
    if None in (lat, lon, speed, track):
        return None
    alts = tuple(None if is_missing(report.get(k)) else round(float(report[k]), 3)
                 for k in ALTITUDE_KEYS if k in report)
    return (round(lat, 7), round(lon, 7), alts, round(speed, 4), round(track, 4))


class TimestampCheck:
    """Stateful check: feed it reports in ARRIVAL order, one call per report."""

    def __init__(self, limits=LIMITS):
        self.limits = limits
        self.newest_pos = {}    # icao24 -> newest position time seen (from messages passing test 1)
        self.newest_where = {}  # icao24 -> (lat, lon) of that newest message
        self.failures = {}      # icao24 -> deque of arrival times of messages failing tests 1-2
        self.memory = {}        # icao24 -> {content: (arrival, position time)}
        self.order = {}         # icao24 -> deque of (arrival, content) for pruning
        self.latest_content = {}

    def check(self, report):
        icao = report.get("icao24")
        lim = self.limits[vehicle_class(report)]
        arrival, claimed = arrival_time(report), claimed_time(report)
        t_pos = _num(report.get("time_position"))
        if claimed is None and t_pos is None:
            return self._result(Verdict.UNKNOWN, "no timestamp on the message")
        if claimed is None:
            claimed = t_pos

        evidence = {"arrival": arrival, "claimed_time": claimed}
        problems = []

        # -- test 1: message age ------------------------------------------------
        age_ok = True
        if arrival is not None:
            age = arrival - claimed
            evidence["age_s"] = round(age, 2)
            if age > lim["max_age_s"]:
                problems.append(f"message is {age:.0f} s old (limit {lim['max_age_s']:.0f} s)")
                age_ok = False
            elif -age > lim["max_future_s"]:
                problems.append(f"timestamp is {-age:.1f} s in the future (limit {lim['max_future_s']:.0f} s)")
                age_ok = False

        # -- test 2: time order --------------------------------------------------
        newest = self.newest_pos.get(icao)
        new_position = t_pos is not None and (newest is None or t_pos > newest)
        if t_pos is not None and newest is not None:
            back = newest - t_pos
            evidence["backwards_s"] = round(max(back, 0.0), 2)
            if back > lim["max_backwards_s"]:
                problems.append(f"position time is {back:.0f} s older than the newest already seen")
            elif back == 0 and SAME_TIME_CONFLICT:
                apart = self._apart(icao, report)
                noise = MOVEMENT_LIMITS[vehicle_class(report)]["noise_m"]
                if apart is not None and apart > noise:
                    evidence["same_time_apart_m"] = round(apart, 1)
                    problems.append(f"same timestamp as the latest message but {apart:.0f} m away "
                                    f"(conflicting duplicate)")
        if new_position and age_ok:
            self.newest_pos[icao] = t_pos
            lat, lon = _num(report.get("latitude")), _num(report.get("longitude"))
            self.newest_where[icao] = None if None in (lat, lon) else (lat, lon)

        # -- test 3: content repeat ---------------------------------------------
        repeat, content_note = self._content(icao, report, arrival if arrival is not None else claimed,
                                             t_pos, new_position, evidence)

        # -- verdict ---------------------------------------------------------------
        when = arrival if arrival is not None else claimed
        fails = self.failures.setdefault(icao, deque())
        if problems:
            fails.append(when)
        while fails and when - fails[0] > CONFIRM_WINDOW_S:
            fails.popleft()
        evidence["failures_in_window"] = len(fails)

        if repeat:
            return self._result(Verdict.SUSPICIOUS, repeat, evidence)
        if problems and len(fails) >= CONFIRM_COUNT:
            return self._result(Verdict.SUSPICIOUS,
                                "; ".join(problems) + f" ({len(fails)} such messages in {CONFIRM_WINDOW_S:.0f} s)",
                                evidence)
        if problems:
            return self._result(Verdict.UNKNOWN, "; ".join(problems) + "; waiting for confirmation", evidence)
        if content_note:
            return self._result(Verdict.UNKNOWN, f"timestamps fine; {content_note}", evidence)
        return self._result(Verdict.OK, "timestamps fine and not a copy of an earlier message", evidence)

    def _apart(self, icao, report):
        where = self.newest_where.get(icao)
        lat, lon = _num(report.get("latitude")), _num(report.get("longitude"))
        if where is None or None in (lat, lon):
            return None
        return haversine_m(where[0], where[1], lat, lon)

    def _content(self, icao, report, now, t_pos, new_position, evidence):
        """Returns (reason if an exact repeat of an older message, else None; note if not tested)."""
        mem = self.memory.setdefault(icao, {})
        order = self.order.setdefault(icao, deque())
        while order and now - order[0][0] > MEMORY_S:
            old_t, old_key = order.popleft()
            if mem.get(old_key, (None,))[0] == old_t:
                del mem[old_key]

        key = content_key(report)
        if key is None:
            return None, "position, speed or heading missing: content not compared"

        reason, note = None, None
        if is_slow(report):
            note = "slow or on the ground: an honest repeat is possible, content not compared"
        elif not new_position:
            note = None   # the feed re-sending its latest position: not a new message to compare
        elif key != self.latest_content.get(icao) and key in mem:
            first_t, first_pos = mem[key]
            evidence["repeat_of"] = first_t
            reason = (f"exact copy of a message first received at t={first_t:.0f} "
                      f"({now - first_t:.0f} s ago): replayed")

        if key not in mem:          # remember when this content was FIRST seen
            mem[key] = (now, t_pos)
            order.append((now, key))
        self.latest_content[icao] = key
        return reason, note

    @staticmethod
    def _result(verdict, reason, evidence=None):
        return CheckResult(CHECK_NAME, verdict, reason, evidence or {})
