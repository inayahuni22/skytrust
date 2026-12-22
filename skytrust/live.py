"""
Live sources for the local API (Week 4, step 9). GET /api/live?since=t serves
these; the deployed site is static and never uses them.

Two sources, picked with the environment variable SKYTRUST_LIVE:

  sim   (default) the drone simulator, played out in real time. It starts at
        the first /api/live request ("feed start"): it simulates the next hour
        of traffic for 10 drones (~2 s), then hands each report to the checks
        only when the wall clock reaches its arrival time, so the checks see it
        exactly as if it had just arrived. The first 5 minutes are run straight
        away (simulated as the 5 minutes BEFORE feed start), so baselines exist
        and the map has trails from the first request.
        SKYTRUST_ATTACK=<type> adds one attack from the attack injector
        (jump, drift, position_only, clone, replay, gps_spoof, replay_sametime)
        on one drone, starting 60 s after feed start and lasting 300 s
        (the evaluation's longest, so slow drifts have time to grow). Its
        parameters are drawn from the injector's usual ranges, so a gentle draw
        can be missed, exactly as in the evaluation. SKYTRUST_SEED=<n> picks
        other traffic and another draw (default 2001).
  adsb  real aircraft from adsb.lol, polled every 180 s in a background thread
        (480 requests a day; the free limit is 500). Polling starts at the first
        /api/live request and stops at a hard daily cap. Live aircraft have no
        per-receiver signal, no filed route and no network fix, so those checks
        say Unknown and a believable aircraft is "Trusted (consistent, not
        independently verified)". Coverage over Dubai is thin (4-5 aircraft).

Either way every report goes through the same Combiner the evaluation used and
is written with serialize.report_entry, so the dashboard reads the same report
shape as a replay. Live data carries no ground truth tag. The feed decides no
label; the dashboard decides none either.

Frame (one /api/live response):
  schema, source ("sim"/"adsb"), label, t0 (unix time of t = 0), now (feed time,
  pass it back as `since`), history_s, stale_s, poll_s (how often the dashboard
  should ask), ended, aircraft [{id, callsign, kind, routes}], active (ids heard
  in the last stale_s), routes {route_id: {corridor_m, points}}, attack (sim
  only, times on the feed clock), status (adsb only), reports (t > since, and
  never older than history_s).
"""

import bisect
import random
import threading
import time
from datetime import datetime, timezone

from skytrust import adsb
from skytrust.checks.route import load_routes
from skytrust.combiner import LOST_CONTACT_S, Combiner
from skytrust.serialize import SCHEMA, report_entry
from skytrust.sim import attacks
from skytrust.sim.drones import simulate

DASHBOARD_POLL_S = 2.0       # the dashboard asks for new reports this often

# --- sim settings ---
SIM_DRONES = 10
SIM_SEED = 2001              # live demo seed: not a threshold seed (< 1000) nor an evaluation seed
SIM_RUN_S = 3600.0           # one hour after feed start; restart the API for more
SIM_WARMUP_S = attacks.WARMUP_S   # 300 s run at start, as the evaluation's warm-up
ATTACK_AT_S = 60.0           # attack starts this long after feed start
ATTACK_DURATION_S = 300.0    # the evaluation's longest event
SIM_HISTORY_S = 120.0        # how far back a first request reaches

# --- adsb settings ---
ADSB_POLL_S = 180.0          # 480 requests/day, under the 500/day free limit
ADSB_DAILY_CAP = 480         # hard stop for the UTC day, whatever the interval
ADSB_HISTORY_S = 900.0       # 5 polls of trail
ADSB_STALE_S = 2 * ADSB_POLL_S + 30   # missed one poll: still shown; missed two: gone

ATTACK_TYPES = attacks.ALL_TYPES + attacks.EXTRA_TYPES


class LiveFeed:
    """What both sources share: the combiner, the labelled report buffer, framing."""

    kind = label = None
    history_s = stale_s = None

    def __init__(self, clock=time.time):
        self.clock = clock
        self.lock = threading.Lock()
        self.t0 = clock()
        self.entries = []            # report entries, in arrival order (t never decreases)
        self.times = []              # entries' t, for bisect
        self.aircraft = {}           # id -> {id, callsign, kind, routes}
        self.last_heard = {}         # id -> t of its latest report
        self.routes = {}             # route_id -> {corridor_m, points}, for routes seen in a report
        self.ended = False

    def _add(self, report, decision, kind, route=None):
        """Store one report the combiner has labelled."""
        e = report_entry(report, decision, self.t0)
        self.entries.append(e)
        self.times.append(e["t"])
        a = self.aircraft.setdefault(e["id"], {"id": e["id"], "callsign": report.get("callsign") or "",
                                                "kind": kind, "routes": []})
        a["callsign"] = report.get("callsign") or a["callsign"]
        if route and route not in a["routes"]:
            a["routes"].append(route)
        self.last_heard[e["id"]] = e["t"]

    def _advance(self, now):
        """Bring the buffer up to feed time `now` (sources override)."""

    def frame(self, since=None):
        with self.lock:
            now = round(self.clock() - self.t0, 1)
            self._advance(now)
            cut = now - self.history_s
            if since is not None:
                cut = max(cut, since)
            i = bisect.bisect_right(self.times, cut)
            active = sorted(a for a, t in self.last_heard.items() if now - t <= self.stale_s)
            return {
                "schema": SCHEMA, "source": self.kind, "label": self.label,
                "t0": round(self.t0, 1), "now": now, "history_s": self.history_s,
                "stale_s": self.stale_s, "poll_s": DASHBOARD_POLL_S, "ended": self.ended,
                "aircraft": list(self.aircraft.values()), "active": active,
                "routes": self.routes, "attack": self.attack_info(), "status": self.status(),
                "reports": self.entries[i:],
            }

    def attack_info(self):
        return None

    def status(self):
        return None


class SimFeed(LiveFeed):
    kind, label = "sim", "Live simulation"
    history_s, stale_s = SIM_HISTORY_S, LOST_CONTACT_S

    def __init__(self, attack=None, seed=SIM_SEED, drones=SIM_DRONES, clock=time.time):
        if attack is not None and attack not in ATTACK_TYPES:
            raise ValueError(f"unknown attack {attack!r}; choose one of {', '.join(ATTACK_TYPES)}")
        boot = clock()
        super().__init__(clock)
        self.t0 = boot - SIM_WARMUP_S            # t = 0 is the start of the simulated warm-up
        rng = random.Random(seed * 7919)          # attack plan: separate stream from the traffic
        icaos = [f"~d{i + 1:05d}" for i in range(drones)]
        self.plan = []
        if attack:
            start = boot + ATTACK_AT_S
            self.plan = [{"attack_id": "L001", "type": attack, "icao24": rng.choice(icaos),
                          "start": round(start, 1), "end": round(start + ATTACK_DURATION_S, 1),
                          "params": attacks.draw_params(rng, attack, start, self.t0)}]
        run = simulate(drones, SIM_WARMUP_S + SIM_RUN_S, self.t0, seed, hooks=attacks.gps_spoof_hooks(self.plan))
        attacks.inject(run, self.plan, rng)       # also sets each report's arrival time 'time'
        self.reports = run.reports                # sorted by arrival time
        self.next = 0
        self.route_rows = {}
        for row in run.routes:
            self.route_rows.setdefault(row["route_id"], []).append(row)
        # The route check knows every filed route, as in the evaluation; the
        # dashboard is only sent a route once a report has flown it.
        self.combiner = Combiner(routes=load_routes(run.routes), network=run.network)

    def _advance(self, now):
        until = self.t0 + now
        while self.next < len(self.reports) and self.reports[self.next]["time"] <= until:
            rep = self.reports[self.next]
            self.next += 1
            decision = self.combiner.process(rep)       # the checks never see the plan or the truth
            route = rep.get("route_id")
            if route and route not in self.routes:
                rows = sorted(self.route_rows[route], key=lambda r: r["seq"])
                self.routes[route] = {"corridor_m": float(rows[0]["corridor_m"]),
                                      "points": [[round(r["latitude"], 5), round(r["longitude"], 5)] for r in rows]}
            self._add(rep, decision, "drone", route)
        self.ended = self.next >= len(self.reports)

    def attack_info(self):
        if not self.plan:
            return None
        a = self.plan[0]
        return {"type": a["type"], "victim": a["icao24"], "params": a["params"],
                "start": round(a["start"] - self.t0, 1), "end": round(a["end"] - self.t0, 1)}


class AdsbFeed(LiveFeed):
    kind, label = "adsb", "Live ADS-B (adsb.lol)"
    history_s, stale_s = ADSB_HISTORY_S, ADSB_STALE_S

    def __init__(self, fetch=adsb.fetch_aircraft, clock=time.time, poll_s=ADSB_POLL_S, cap=ADSB_DAILY_CAP):
        super().__init__(clock)
        self.fetch = fetch
        self.poll_s = poll_s
        self.cap = cap
        self.combiner = Combiner()     # no routes, no network feed: those checks say Unknown
        self.polls = {}                # UTC date -> requests made that day
        self.last_poll = None
        self.last_error = None
        self.last_count = None
        self.thread = None
        self.stop = threading.Event()

    def poll_once(self):
        """One request to adsb.lol; every aircraft in the box goes through the checks."""
        day = datetime.fromtimestamp(self.clock(), timezone.utc).date().isoformat()
        with self.lock:
            if self.polls.get(day, 0) >= self.cap:
                self.last_error = f"daily cap of {self.cap} requests reached; polling resumes at 00:00 UTC"
                return
            self.polls = {day: self.polls.get(day, 0) + 1}     # keep only today's count
        try:
            api_time, aircraft = self.fetch()                   # network call outside the lock
        except Exception as e:                                  # rate limit, timeout, bad JSON...
            with self.lock:
                self.last_poll, self.last_error = round(self.clock() - self.t0, 1), str(e)
            return
        poll_time = self.clock()
        with self.lock:
            inside = [ac for ac in aircraft if adsb.in_box(ac)]
            for ac in inside:
                row = adsb.aircraft_to_row(round(poll_time, 1), api_time, ac)
                row["time"] = row["poll_time"]                  # arrival time: when we received it
                self._add(row, self.combiner.process(row), "aircraft")
            self.last_poll, self.last_error, self.last_count = round(poll_time - self.t0, 1), None, len(inside)

    def _loop(self):
        while not self.stop.is_set():
            self.poll_once()
            self.stop.wait(self.poll_s)

    def start(self):
        """Start polling in the background (once). Called on the first /api/live request."""
        if self.thread is None:
            self.thread = threading.Thread(target=self._loop, name="adsb-poller", daemon=True)
            self.thread.start()

    def frame(self, since=None):
        self.start()
        return super().frame(since)

    def status(self):
        now = round(self.clock() - self.t0, 1)
        return {"poll_interval_s": self.poll_s, "daily_cap": self.cap,
                "requests_today": sum(self.polls.values()), "last_poll": self.last_poll,
                "next_poll_in_s": None if self.last_poll is None else max(0.0, round(self.last_poll + self.poll_s - now)),
                "aircraft_in_box": self.last_count, "error": self.last_error}


def describe(mode, attack, seed=SIM_SEED):
    """What /api/health says about the live source, without starting it."""
    if mode == "adsb":
        return {"source": "adsb", "label": AdsbFeed.label, "attack": None, "seed": None}
    return {"source": "sim", "label": SimFeed.label, "attack": attack, "seed": seed}


def check_config(mode, attack):
    """Refuse a bad SKYTRUST_LIVE / SKYTRUST_ATTACK at startup, not at the first request."""
    if mode not in ("sim", "adsb"):
        raise ValueError(f"SKYTRUST_LIVE={mode!r}: use sim or adsb")
    if attack and mode != "sim":
        raise ValueError("SKYTRUST_ATTACK only applies to SKYTRUST_LIVE=sim")
    if attack and attack not in ATTACK_TYPES:
        raise ValueError(f"SKYTRUST_ATTACK={attack!r}: use one of {', '.join(ATTACK_TYPES)}")


def make_feed(mode, attack, seed=SIM_SEED):
    check_config(mode, attack)
    return AdsbFeed() if mode == "adsb" else SimFeed(attack=attack, seed=seed)
