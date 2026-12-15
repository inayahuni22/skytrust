"""
Attack injector for simulated drones (Week 3).

Takes an honest simulator run (SimRun) and injects labelled attack events.
Each event has an attack_id; every message it falsifies or adds is marked in
the ground truth (truth.csv: attack_id, injected, true and transmitter
positions). The checks never see the truth.

Who transmits matters for the independent sources:
  - ROGUE OPERATOR (attacks 1-3): the real drone sends falsified data about
    itself. Signal and network fixes still come from the drone's TRUE position.
  - EXTERNAL ATTACKER (attacks 4-5): a ground transmitter at a fixed spot with
    its own power. It can't silence the real drone, so its messages are ADDED
    alongside the real ones. It isn't the registered modem: no network fix.
  - GPS SPOOF (attack 6): happens INSIDE the simulator. A spoofer drags the
    drone's GNSS fix; the autopilot keeps the fake fix on the route, so the real
    drone leaves the route while its reports stay on it. The drone transmits
    honestly from its true position (rss, network see the truth). Needs the
    hooks from gps_spoof_hooks() passed to simulate().

Attacks and parameters (drawn from fixed ranges, never chosen by what the
checks catch; the ranges include gentle cases below some thresholds on purpose):
  1 jump            constant offset 100-2000 m (log-uniform), any bearing; velocity honest
  2 drift           offset grows at 0.5-3 m/s up to 100-1000 m, any bearing;
                    reported velocity faked to match (self-consistent)
  3 position_only   same growing offset as 2, velocity left honest
  4 clone           attacker sends the victim's ID with the victim's track shifted
                    300-3000 m, interleaved 1 s after each real message
  5 replay          attacker re-broadcasts the victim's messages from 30-600 s
                    earlier, either re-stamped to now or with the old timestamps
  6 gps_spoof       fix dragged at 0.3-2 m/s in a fixed direction (slow, as real
                    spoofers do, to avoid jumps); afterwards the drone flies back
Every event lasts 60-300 s and starts at least 300 s into the run.
"""

import math

from skytrust.sim.drones import offset
from skytrust.sim.radio import RECEIVERS, Transmitter

ROGUE = ("jump", "drift", "position_only")
EXTERNAL = ("clone", "replay")
IN_FLIGHT = ("gps_spoof",)
ALL_TYPES = ROGUE + EXTERNAL + IN_FLIGHT      # the default plan (unchanged since seeds 1101-1103)
# Added after the first evaluation, selectable by name only (--kinds), so the
# default plan and earlier seeds are unchanged:
#   replay_sametime  like replay, but each copy carries the EXACT timestamp of the
#                    live message it follows (the deliberate form of the A034 miss)
EXTRA_TYPES = ("replay_sametime",)

DURATION_RANGE_S = (60.0, 300.0)
WARMUP_S = 300.0                    # baselines exist before any attack starts
ATTACKER_ALT_M = 2.0


def _log_uniform(rng, lo, hi):
    return math.exp(rng.uniform(math.log(lo), math.log(hi)))


def draw_params(rng, kind, start, run_start):
    """Parameters for one event of this kind (see module docstring)."""
    b = rng.uniform(0, 360)
    if kind == "jump":
        return {"offset_m": round(_log_uniform(rng, 100, 2000), 1), "bearing_deg": round(b, 1)}
    if kind in ("drift", "position_only"):
        return {"rate_ms": round(rng.uniform(0.5, 3.0), 2), "max_offset_m": round(rng.uniform(100, 1000), 1),
                "bearing_deg": round(b, 1)}
    if kind == "clone":
        return {"shift_m": round(_log_uniform(rng, 300, 3000), 1), "bearing_deg": round(b, 1)}
    if kind == "replay_sametime":
        return {"delay_s": round(rng.uniform(30, min(600.0, start - run_start)), 1)}
    if kind == "replay":
        max_delay = min(600.0, start - run_start)
        return {"delay_s": round(rng.uniform(30, max_delay), 1), "restamp": rng.random() < 0.5}
    if kind == "gps_spoof":
        return {"rate_ms": round(rng.uniform(0.3, 2.0), 2), "bearing_deg": round(b, 1)}
    raise ValueError(kind)


def plan_attacks(rng, icaos, kinds, per_kind, run_start, duration_s):
    """One event per attacked drone: per_kind events of each kind, on distinct drones."""
    if len(kinds) * per_kind > len(icaos):
        raise ValueError("not enough drones for one attack each")
    victims = rng.sample(sorted(icaos), len(kinds) * per_kind)
    plan, n = [], 0
    for kind in kinds:
        for _ in range(per_kind):
            dur = rng.uniform(*DURATION_RANGE_S)
            start = run_start + rng.uniform(WARMUP_S, duration_s - dur - 60)
            n += 1
            plan.append({"attack_id": f"A{n:03d}", "type": kind, "icao24": victims[n - 1],
                         "start": round(start, 1), "end": round(start + dur, 1),
                         "params": draw_params(rng, kind, start, run_start)})
    return plan


def _move(lat, lon, dist_m, bearing_deg):
    b = math.radians(bearing_deg)
    return offset(lat, lon, dist_m * math.sin(b), dist_m * math.cos(b))


def _attacker_site(rng, victim_reports):
    """A ground spot 300-1500 m from the receiver nearest the victim's first message."""
    first = victim_reports[0]
    rid = first.get("receiver_id") or min(
        RECEIVERS, key=lambda r: (RECEIVERS[r][0] - first["latitude"]) ** 2 + (RECEIVERS[r][1] - first["longitude"]) ** 2)
    rx_lat, rx_lon = RECEIVERS[rid][0], RECEIVERS[rid][1]
    return (*_move(rx_lat, rx_lon, rng.uniform(300, 1500), rng.uniform(0, 360)), ATTACKER_ALT_M)


# --- rogue operator: falsify the drone's own messages ------------------------------

def apply_rogue(spec, reports, truth):
    """Offset positions (and for 'drift' the velocity) of the victim's messages in the window."""
    p, kind = spec["params"], spec["type"]
    b = math.radians(p["bearing_deg"])
    for r in reports:
        if r["icao24"] != spec["icao24"] or not spec["start"] <= r["time"] < spec["end"]:
            continue
        elapsed = r["time"] - spec["start"]
        if kind == "jump":
            dist, growing = p["offset_m"], False
        else:
            dist = min(p["rate_ms"] * elapsed, p["max_offset_m"])
            growing = dist < p["max_offset_m"]
        r["latitude"], r["longitude"] = (round(v, 6) for v in _move(r["latitude"], r["longitude"], dist,
                                                                    p["bearing_deg"]))
        if kind == "drift" and growing and r["velocity"] is not None and r["true_track"] is not None:
            # Make the reported velocity match the fake path (self-consistent fake)
            h = math.radians(r["true_track"])
            ve = r["velocity"] * math.sin(h) + p["rate_ms"] * math.sin(b)
            vn = r["velocity"] * math.cos(h) + p["rate_ms"] * math.cos(b)
            r["velocity"] = round(math.hypot(ve, vn), 2)
            r["true_track"] = round(math.degrees(math.atan2(ve, vn)) % 360, 1)
        truth[r["msg_id"]].update(attack_id=spec["attack_id"], injected=True)


# --- external attacker: add messages under the victim's ID ---------------------------

def _injected_copy(src, msg_id, arrival, site, radio, rng, lat=None, lon=None, restamp_to=None):
    msg = dict(src)
    msg["msg_id"] = msg_id
    msg["time"] = round(arrival, 1)
    if lat is not None:
        msg["latitude"], msg["longitude"] = round(lat, 6), round(lon, 6)
    if restamp_to is not None:
        for k in ("poll_time", "api_time", "time_position", "last_contact"):
            msg[k] = round(restamp_to, 1)
    msg["receiver_id"], msg["rss"] = radio.receive(rng, arrival, *site)
    return msg


def add_clone(spec, rng, reports, truth):
    """A second transmitter with the victim's ID, sending the victim's track shifted."""
    p = spec["params"]
    victim = [r for r in reports if r["icao24"] == spec["icao24"]]
    site, radio = _attacker_site(rng, victim), Transmitter(rng)
    spec["params"]["attacker_lat"], spec["params"]["attacker_lon"] = round(site[0], 6), round(site[1], 6)
    added = []
    for i, r in enumerate(x for x in victim if spec["start"] <= x["time"] < spec["end"]):
        lat, lon = _move(r["latitude"], r["longitude"], p["shift_m"], p["bearing_deg"])
        t = r["time"] + 1.0
        msg = _injected_copy(r, f"{spec['icao24']}-{spec['attack_id']}-{i:05d}", t, site, radio, rng,
                             lat, lon, restamp_to=t)
        added.append(msg)
        truth[msg["msg_id"]] = _truth_injected(msg, spec, site)
    return added


def add_replay(spec, rng, reports, truth):
    """Re-broadcast the victim's earlier messages from the attacker's spot."""
    p = spec["params"]
    victim = [r for r in reports if r["icao24"] == spec["icao24"]]
    site, radio = _attacker_site(rng, victim), Transmitter(rng)
    spec["params"]["attacker_lat"], spec["params"]["attacker_lon"] = round(site[0], 6), round(site[1], 6)
    added = []
    recorded = [r for r in victim if spec["start"] - p["delay_s"] <= r["time"] < spec["end"] - p["delay_s"]]
    for i, r in enumerate(recorded):
        arrival = r["time"] + p["delay_s"] + 0.5         # interleaved with the live messages
        msg = _injected_copy(r, f"{spec['icao24']}-{spec['attack_id']}-{i:05d}", arrival, site, radio, rng,
                             restamp_to=arrival if p["restamp"] else None)
        added.append(msg)
        truth[msg["msg_id"]] = _truth_injected(msg, spec, site)
    return added


def add_replay_sametime(spec, rng, reports, truth):
    """Re-broadcast earlier messages, each stamped with the live message's own timestamp."""
    p = spec["params"]
    victim = [r for r in reports if r["icao24"] == spec["icao24"]]
    site, radio = _attacker_site(rng, victim), Transmitter(rng)
    spec["params"]["attacker_lat"], spec["params"]["attacker_lon"] = round(site[0], 6), round(site[1], 6)
    added = []
    live = [r for r in victim if spec["start"] <= r["time"] < spec["end"]]
    for i, r in enumerate(live):
        old = min(victim, key=lambda x: abs(x["time"] - (r["time"] - p["delay_s"])))
        msg = _injected_copy(old, f"{spec['icao24']}-{spec['attack_id']}-{i:05d}", r["time"] + 0.1, site, radio,
                             rng, restamp_to=r["time"])
        added.append(msg)
        truth[msg["msg_id"]] = _truth_injected(msg, spec, site)
    return added


def _truth_injected(msg, spec, site):
    return {"msg_id": msg["msg_id"], "icao24": msg["icao24"], "time": msg["time"],
            "true_lat": None, "true_lon": None, "true_alt": None,      # no drone behind this message
            "tx_lat": round(site[0], 7), "tx_lon": round(site[1], 7), "tx_alt": site[2],
            "attack_id": spec["attack_id"], "injected": True}


def gps_spoof_hooks(plan):
    """{icao24: hook(drone, t)} for simulate(): sets the spoof offset each second."""
    hooks = {}
    for spec in plan:
        if spec["type"] != "gps_spoof":
            continue
        p = spec["params"]
        b = math.radians(p["bearing_deg"])

        def hook(drone, t, spec=spec, p=p, b=b):
            if spec["start"] <= t < spec["end"]:
                d = p["rate_ms"] * (t - spec["start"])
                drone.spoof = [d * math.sin(b), d * math.cos(b)]
                drone.displacement = [-drone.spoof[0], -drone.spoof[1]]   # autopilot keeps the FAKE fix on route
            elif t >= spec["end"] and any(drone.spoof):
                drone.spoof = [0.0, 0.0]                                   # spoofer off: drone flies back
        hooks[spec["icao24"]] = hook
    return hooks


def inject(run, plan, rng):
    """Apply a plan of rogue and external attacks to a SimRun in place. Adds an
    arrival-time column 'time' (replays can carry old timestamps)."""
    for r in run.reports:
        r["time"] = r["time_position"]
    truth = {t["msg_id"]: t for t in run.truth}
    added = []
    for spec in plan:
        if spec["type"] == "gps_spoof":
            # Already flown by the simulator; label the messages sent while spoofed
            for r in run.reports:
                if r["icao24"] == spec["icao24"] and spec["start"] <= r["time"] < spec["end"]:
                    truth[r["msg_id"]].update(attack_id=spec["attack_id"], injected=True)
        elif spec["type"] in ROGUE:
            apply_rogue(spec, run.reports, truth)
        elif spec["type"] == "clone":
            added += add_clone(spec, rng, run.reports, truth)
        elif spec["type"] == "replay":
            added += add_replay(spec, rng, run.reports, truth)
        elif spec["type"] == "replay_sametime":
            added += add_replay_sametime(spec, rng, run.reports, truth)
    run.reports = sorted(run.reports + added, key=lambda r: r["time"])
    run.truth = sorted(truth.values(), key=lambda t: t["time"])
    return run
