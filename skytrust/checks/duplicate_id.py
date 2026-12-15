"""
Duplicate-ID check.

Question: is the same ID being used by two transmitters at once?

How it works (per ID):
  - Keep a few short TRACKS. A new message joins the track it is physically
    reachable from: distance from that track's last position <= the movement
    check's speed limit x time since + its noise allowance (the same validated
    physics limits). If it is reachable from several, it joins the closest.
  - Reachable from none -> it starts a new track.
  - A track expires after 30 s without a message.
  - Times are the messages' CLAIMED position times. A message whose claimed
    time is NOT newer than the ID's latest track time is left to the timestamp
    check (UNKNOWN) and never starts a track: an old-stamped replay is
    consistent with its own old times, and a re-sent stale position is no new
    evidence. A message stamped in the future (beyond the timestamp check's
    tolerance) is left to the timestamp check too, so a forged clock can't make
    every later honest message "not newer".

Verdict: SUSPICIOUS when two tracks are both active and EACH has at least 2
messages since the two started coexisting (since the newer track's first
message, within the last 30 s). That is ALTERNATION: both keep receiving
messages, the signature of a clone or a re-stamped replay interleaved with the
live drone. A single jump (the old track never continues) is the movement
check's job, not this one's, and does not trigger it.

Limitation: two transmitters closer than one report interval's reachable
distance can't be told apart (drones ~25-65 m, aircraft ~0.4-3.8 km).
"""

from skytrust.checks.movement import LIMITS as MOVEMENT_LIMITS, haversine_m
from skytrust.checks.result import CheckResult, Verdict
from skytrust.checks.timestamp import LIMITS as TIMESTAMP_LIMITS, arrival_time
from skytrust.checks.util import is_missing, vehicle_class

CHECK_NAME = "duplicate_id"

WINDOW_S = 30.0          # track expiry and the counting window
MIN_MESSAGES = 2         # per track, since the tracks coexist
MAX_TRACKS = 4           # per ID; the stalest is dropped when a fifth is needed


class _Track:
    def __init__(self, t, lat, lon):
        self.first = t
        self.times = [t]
        self.lat, self.lon = lat, lon

    @property
    def latest(self):
        return self.times[-1]

    def add(self, t, lat, lon):
        self.times.append(t)
        self.lat, self.lon = lat, lon

    def count_since(self, since):
        return sum(1 for x in self.times if x >= since)


class DuplicateIdCheck:
    """Stateful check: feed it reports in arrival order, one call per report."""

    def __init__(self, limits=MOVEMENT_LIMITS, window_s=WINDOW_S, min_messages=MIN_MESSAGES):
        self.limits = limits
        self.window = window_s
        self.min_messages = min_messages
        self.tracks = {}         # icao24 -> list of _Track
        self.last_result = {}

    def check(self, report):
        icao = report.get("icao24")
        result = self._judge(icao, report)
        if result is not None:
            self.last_result[icao] = result
            return result
        return self.last_result.get(icao) or self._result(Verdict.UNKNOWN, "repeated position, no new evidence")

    def _judge(self, icao, report):
        vclass = vehicle_class(report)
        lim = self.limits[vclass]
        t, lat, lon = (report.get(k) for k in ("time_position", "latitude", "longitude"))
        if is_missing(t) or is_missing(lat) or is_missing(lon):
            return self._result(Verdict.UNKNOWN, "position or position time missing")
        t, lat, lon = float(t), float(lat), float(lon)

        arrival = arrival_time(report)
        if arrival is not None and t - arrival > TIMESTAMP_LIMITS[vclass]["max_future_s"]:
            return self._result(Verdict.UNKNOWN, "timestamp in the future: left to the timestamp check")

        tracks = [tr for tr in self.tracks.get(icao, []) if t - tr.latest <= self.window]
        newest = max((tr.latest for tr in tracks), default=None)
        if newest is not None and t <= newest:
            same = any(tr.latest == t and haversine_m(tr.lat, tr.lon, lat, lon) <= lim["noise_m"]
                       for tr in tracks)
            if same:
                return None        # stale re-send of the latest position: keep the last verdict
            return self._result(Verdict.UNKNOWN,
                                "claimed time is not newer than this ID's latest: left to the timestamp check")

        # Join the closest reachable track, or start a new one
        best, best_d = None, None
        for tr in tracks:
            d = haversine_m(tr.lat, tr.lon, lat, lon)
            if d <= lim["max_speed"] * (t - tr.latest) + lim["noise_m"] and (best is None or d < best_d):
                best, best_d = tr, d
        if best is not None:
            best.add(t, lat, lon)
        else:
            best = _Track(t, lat, lon)
            tracks.append(best)
            if len(tracks) > MAX_TRACKS:
                tracks.remove(min(tracks, key=lambda tr: tr.latest))
        for tr in tracks:
            tr.times = [x for x in tr.times if t - x <= self.window]
        self.tracks[icao] = tracks

        evidence = {"tracks_active": len(tracks)}
        if len(tracks) == 1:
            if len(best.times) == 1 and newest is None:
                return self._result(Verdict.UNKNOWN, "first position for this ID", evidence)
            return self._result(Verdict.OK, "one track: no sign of a second transmitter", evidence)

        # Two or more tracks: does any pair alternate?
        for i, a in enumerate(tracks):
            for b in tracks[i + 1:]:
                since = max(a.first, b.first, t - self.window)
                na, nb = a.count_since(since), b.count_since(since)
                if na >= self.min_messages and nb >= self.min_messages:
                    apart = haversine_m(a.lat, a.lon, b.lat, b.lon)
                    evidence.update({"tracks_apart_m": round(apart, 1), "messages_a": na, "messages_b": nb})
                    return self._result(
                        Verdict.SUSPICIOUS,
                        f"two tracks {apart / 1000:.2f} km apart both active under this ID "
                        f"({na} and {nb} messages in the last {t - since:.0f} s): positions alternate",
                        evidence)
        others = [tr for tr in tracks if tr is not best]
        apart = min(haversine_m(tr.lat, tr.lon, lat, lon) for tr in others)
        evidence["tracks_apart_m"] = round(apart, 1)
        return self._result(Verdict.UNKNOWN,
                            f"a second position {apart / 1000:.2f} km away under this ID; "
                            f"waiting to see whether both continue", evidence)

    @staticmethod
    def _result(verdict, reason, evidence=None):
        return CheckResult(CHECK_NAME, verdict, reason, evidence or {})
