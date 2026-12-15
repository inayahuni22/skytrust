"""
Simple, honest drone traffic simulator for Dubai.

Each drone flies repeated missions of one type from an inland hub:
  - delivery:   hub -> customer (1-4 km away) -> hub
  - inspection: hub -> structure, circle it a few times, -> hub
  - survey:     hub -> "lawnmower" back-and-forth lines over a rectangle -> hub

Drones fly straight lines between waypoints at a cruise speed and altitude
chosen per drone. They accelerate gently (2.5 m/s2), stop at sharp corners and
slow down for gentle ones, like real multirotors on waypoint missions. Each
drone reports a position every 2 seconds. Small GPS noise is added to the
*reported* position only.

Imperfect path-following (kept simple):
  - Wind gusts push each drone off its planned path; the autopilot pulls it
    back. Gust = a random wind velocity that wanders around zero (changes over
    ~5 s); the off-path error grows from the gust and decays back towards the
    path over ~3 s. The result is a smooth drift of a few metres, more on
    windier days. One wind speed per simulation (2-10 m/s, light to moderate).
  - Corner cutting: like a real autopilot, a drone switches to the next
    waypoint once it is within a few metres of the current one, so gentle
    corners are rounded slightly. It brakes to the corner speed by then.
    Sharp corners, where it stops anyway, are flown to the point.
  - Reported velocity includes the drift (a real GNSS reports ground velocity).

Each filed route carries a declared corridor (default 30 m sideways, 20 m
vertical; see skytrust/checks/route.py for where those numbers come from).

No attacks here: this is the "honest" baseline traffic.

Radio side (skytrust/sim/radio.py): each report is also received by our
ground receivers (rss), and the mobile network gives an independent position
fix of the drone's modem every 5 s.

Main entry point: simulate(n_drones, duration_s, start_time, seed, wind_ms)
  -> SimRun with reports, routes, network fixes and ground truth (lists of dicts).
  Ground truth (true positions, attack labels) is kept OUT of the reports, so
  no check can read it by accident.
"""

import math
import random
from dataclasses import dataclass, field

from skytrust.sim.radio import NETWORK_INTERVAL_S, Transmitter, network_fix

# --- Settings -----------------------------------------------------------------

REPORT_INTERVAL_S = 2.0         # seconds between position reports
SPEED_RANGE = (5.0, 20.0)       # cruise ground speed, m/s
ALT_RANGE = (30.0, 120.0)       # cruise altitude above ground, m

GPS_NOISE_H_M = 2.0             # std dev of horizontal GPS error, metres
GPS_NOISE_V_M = 3.0             # std dev of vertical GPS error, metres
SPEED_NOISE_MS = 0.3            # std dev of reported speed error, m/s
HEADING_NOISE_DEG = 2.0         # std dev of reported heading error, degrees

# Speed changes and corners. Real multirotors can't change velocity instantly:
# they accelerate gently, stop at sharp corners (as waypoint missions do) and
# slow down for gentle ones.
ACCEL_MS2 = 2.5                 # how fast drones speed up / slow down, m/s2
SHARP_TURN_DEG = 60             # corners sharper than this: stop at the waypoint
MIN_SPEED_MS = 0.3              # keep creeping so a stopping drone always arrives
SUB_STEP_S = 0.1                # small time steps for smooth motion

# Wind and path-following (see the module docstring)
WIND_RANGE_MS = (2.0, 10.0)     # mean wind speed for the whole simulation
GUST_FACTOR = 0.1               # std dev of the gust's effect on ground velocity: 10% of the
                                # wind speed (the autopilot resists most of the gust itself)
GUST_VERTICAL_RATIO = 0.3       # vertical gusts are weaker than horizontal ones
GUST_TIME_S = 5.0               # how long a gust lasts (correlation time)
CORRECTION_TIME_S = 3.0         # how fast the autopilot pulls back to the path
ACCEPT_TIME_S = 1.0             # gentle corners: waypoint reached within 1 s of flight
ACCEPT_MAX_M = 10.0             # ... at corner speed, but never more than 10 m away.
                                # Sharp corners (stop) are flown to the point, as real missions do.

# GPS spoofing (attack 6, driven by skytrust/sim/attacks.py through simulate(hooks=...)).
# While spoofed, the drone's GNSS reads true position + spoof offset; the autopilot
# keeps that FAKE fix on the route, so the real drone ends up off the route by the
# offset. When the spoofer stops, the GNSS is right again and the autopilot flies
# back to the route at RETURN_SPEED_MS.
RETURN_SPEED_MS = 3.0

# Declared corridor filed with every route (operator's operational volume)
CORRIDOR_H_M = 30.0
CORRIDOR_V_M = 20.0

PATTERNS = ["delivery", "inspection", "survey"]

# Inland launch hubs (lat, lon), away from the airports
HUBS = {
    "Al Quoz":               (25.135, 55.230),
    "Al Barsha South":       (25.060, 55.220),
    "Silicon Oasis":         (25.120, 55.385),
    "Business Bay":          (25.185, 55.270),
    "Dubai Investments Park": (24.985, 55.170),
}

# Airports are no-fly zones: no waypoint may be within NO_FLY_RADIUS_M of these
AIRPORTS = {
    "DXB": (25.2532, 55.3657),
    "DWC": (24.8960, 55.1610),
}
NO_FLY_RADIUS_M = 5000

# Same columns as scripts/collect_opensky.py and collect_adsb.py, plus extras.
# Fields that don't apply to a simulated drone are left empty (None).
REPORT_COLUMNS = [
    "poll_time", "api_time", "icao24", "callsign", "origin_country",
    "time_position", "last_contact", "longitude", "latitude",
    "baro_altitude",    # empty: drones report GPS height, not barometric
    "on_ground", "velocity", "true_track", "vertical_rate", "sensors",
    "geo_altitude",     # metres above ground (Dubai is ~sea level)
    "squawk", "spi", "position_source",
    # --- extras ---
    "msg_id",           # unique per message (joins to ground truth)
    "rss",              # signal strength at our receiver, dB (empty if out of range)
    "receiver_id",      # which receiver measured it
    "source",           # always "sim_drone"
    "route_id",         # which filed route this drone is flying (see routes)
    "pattern",          # delivery / inspection / survey
]

TRUTH_COLUMNS = ["msg_id", "icao24", "time", "true_lat", "true_lon", "true_alt",
                 "tx_lat", "tx_lon", "tx_alt", "attack_id", "injected"]
NETWORK_COLUMNS = ["icao24", "time", "latitude", "longitude"]

ROUTE_COLUMNS = ["icao24", "callsign", "route_id", "pattern", "seq", "latitude", "longitude", "altitude",
                 "corridor_m", "corridor_v_m"]


# --- Geometry -----------------------------------------------------------------
# Over a few tens of km the Earth is flat enough: convert lat/lon to metres
# east/north of a reference point and back.

M_PER_DEG_LAT = 111_320.0


def m_per_deg_lon(lat):
    return M_PER_DEG_LAT * math.cos(math.radians(lat))


def offset(lat, lon, east_m, north_m):
    """Return the (lat, lon) that is east_m / north_m metres away from (lat, lon)."""
    return lat + north_m / M_PER_DEG_LAT, lon + east_m / m_per_deg_lon(lat)


def to_xy(lat, lon, ref_lat, ref_lon):
    """Metres east/north of the reference point."""
    return (lon - ref_lon) * m_per_deg_lon(ref_lat), (lat - ref_lat) * M_PER_DEG_LAT


def distance_m(a, b):
    """Approximate distance in metres between two (lat, lon) points."""
    x, y = to_xy(b[0], b[1], a[0], a[1])
    return math.hypot(x, y)


def bearing_deg(a, b):
    """Compass bearing (0 = north, 90 = east) from point a to point b."""
    x, y = to_xy(b[0], b[1], a[0], a[1])
    return math.degrees(math.atan2(x, y)) % 360


def in_no_fly_zone(point):
    return any(distance_m(point, ap) < NO_FLY_RADIUS_M for ap in AIRPORTS.values())


def random_point_near(rng, center, min_m, max_m):
    """A random point min_m..max_m metres from center, outside no-fly zones."""
    while True:
        dist = rng.uniform(min_m, max_m)
        ang = rng.uniform(0, 2 * math.pi)
        p = offset(center[0], center[1], dist * math.sin(ang), dist * math.cos(ang))
        if not in_no_fly_zone(p):
            return p


# --- Mission patterns ---------------------------------------------------------
# Each function returns a list of (lat, lon) waypoints that starts and ends at the hub.

def delivery_route(rng, hub):
    """Straight out to a customer and straight back."""
    customer = random_point_near(rng, hub, 1000, 4000)
    return [hub, customer, hub]


def inspection_route(rng, hub):
    """Fly to a structure, orbit it 2-4 times, fly home."""
    target = random_point_near(rng, hub, 500, 2000)
    radius = rng.uniform(60, 150)
    laps = rng.randint(2, 4)
    points_per_lap = 12                       # 12 points = one every 30 degrees
    start_angle = bearing_deg(target, hub)    # start on the side facing the hub
    orbit = []
    for i in range(laps * points_per_lap + 1):
        ang = math.radians(start_angle + i * 360 / points_per_lap)
        orbit.append(offset(target[0], target[1], radius * math.sin(ang), radius * math.cos(ang)))
    return [hub] + orbit + [hub]


def survey_route(rng, hub):
    """Lawnmower pattern: parallel lines across a rectangle, alternating direction."""
    corner = random_point_near(rng, hub, 500, 2500)
    width = rng.uniform(400, 800)     # length of each line, metres
    height = rng.uniform(400, 800)    # total distance covered across lines
    spacing = 80                      # gap between lines (camera footprint)
    route = [hub]
    n_lines = int(height // spacing) + 1
    for i in range(n_lines):
        north = i * spacing
        xs = (0, width) if i % 2 == 0 else (width, 0)
        for east in xs:
            route.append(offset(corner[0], corner[1], east, north))
    route.append(hub)
    return route


ROUTE_BUILDERS = {
    "delivery": delivery_route,
    "inspection": inspection_route,
    "survey": survey_route,
}


# --- Drone --------------------------------------------------------------------

class Drone:
    """One drone: its fixed settings, its current mission, and where it is now."""

    def __init__(self, number, rng, gust_sigma=0.0):
        self.rng = rng
        self.gust_sigma = gust_sigma          # m/s, horizontal gust strength
        self.gust = [0.0, 0.0, 0.0]          # current gust velocity east/north/up, m/s
        self.drift = [0.0, 0.0, 0.0]         # current offset from the planned path, m
        self.radio = Transmitter(rng)        # its Remote ID transmitter (power offset, shadowing)
        self.spoof = [0.0, 0.0]              # GNSS error forced by a spoofer, east/north m
        self.displacement = [0.0, 0.0]       # true position minus where the autopilot thinks it is
        self.return_rate = [0.0, 0.0]        # m/s, flying back to the route after a spoof
        self.n_msgs = 0
        self.icao24 = f"~d{number:05d}"      # '~' = non-ICAO address, can't clash with real aircraft
        self.callsign = f"DRN{number:03d}"
        self.pattern = rng.choice(PATTERNS)
        self.hub = HUBS[rng.choice(list(HUBS))]
        self.cruise = rng.uniform(*SPEED_RANGE)   # top speed on straight legs
        self.speed = 0.0                         # current speed (starts on the pad)
        self.altitude = rng.uniform(*ALT_RANGE)
        self.mission_count = 0
        self.routes = []                     # all filed routes (for routes.csv)
        self.position = self.hub
        self._new_mission()

    def _new_mission(self):
        """File a new route of this drone's pattern and start flying it."""
        self.mission_count += 1
        self.route_id = f"{self.callsign}-R{self.mission_count:02d}"
        self.waypoints = ROUTE_BUILDERS[self.pattern](self.rng, self.hub)
        self.corner_speeds = self._corner_speeds()
        self.next_wp = 1                     # index of the waypoint we're flying towards
        self.position = self.waypoints[0]
        self.heading = bearing_deg(self.waypoints[0], self.waypoints[1])
        for seq, (lat, lon) in enumerate(self.waypoints):
            self.routes.append({
                "icao24": self.icao24, "callsign": self.callsign,
                "route_id": self.route_id, "pattern": self.pattern, "seq": seq,
                "latitude": round(lat, 6), "longitude": round(lon, 6),
                "altitude": round(self.altitude, 1),
                "corridor_m": CORRIDOR_H_M, "corridor_v_m": CORRIDOR_V_M,
            })

    def _corner_speeds(self):
        """Fastest speed allowed when passing each waypoint.

        Changing direction by angle theta (radians) at speed v needs a velocity
        change of about v * theta. We let that take ~2 s at ACCEL_MS2, so
        v <= 2 * ACCEL_MS2 / theta. Sharp corners and the final waypoint: stop.
        """
        wps = self.waypoints
        speeds = [0.0]                       # start of route: on the pad
        for i in range(1, len(wps)):
            if i == len(wps) - 1:
                speeds.append(0.0)           # land back at the hub
                continue
            turn = abs((bearing_deg(wps[i], wps[i + 1]) - bearing_deg(wps[i - 1], wps[i]) + 180) % 360 - 180)
            if turn > SHARP_TURN_DEG:
                speeds.append(0.0)
            elif turn < 1:
                speeds.append(self.cruise)
            else:
                speeds.append(min(self.cruise, 2 * ACCEL_MS2 / math.radians(turn)))
        return speeds

    def advance(self, dt):
        """Fly along the route for dt seconds, in small sub-steps.

        Each sub-step: pick the speed we want (cruise, or slower if we must brake
        for the next corner), change speed towards it by at most ACCEL_MS2, then move.
        """
        steps = round(dt / SUB_STEP_S)
        for _ in range(steps):
            target = self.waypoints[self.next_wp]
            gap = distance_m(self.position, target)
            corner = self.corner_speeds[self.next_wp]
            # Gentle corners are cut: switch to the next leg this far before the waypoint
            accept = min(ACCEPT_MAX_M, corner * ACCEPT_TIME_S)
            # Fastest speed from which we can still brake to the corner speed by the switch point
            desired = min(self.cruise, math.sqrt(corner ** 2 + 2 * ACCEL_MS2 * max(0.0, gap - accept)))
            change = max(-ACCEL_MS2 * SUB_STEP_S, min(ACCEL_MS2 * SUB_STEP_S, desired - self.speed))
            self.speed = max(MIN_SPEED_MS, self.speed + change)

            self._blow(SUB_STEP_S)
            self._return_to_path(SUB_STEP_S)

            move = self.speed * SUB_STEP_S
            if accept > 0 and gap <= accept and self.next_wp < len(self.waypoints) - 1:
                # Close enough: turn towards the next waypoint now (cuts the corner)
                self.next_wp += 1
                continue
            if move < gap:
                frac = move / gap
                self.heading = bearing_deg(self.position, target)
                self.position = (
                    self.position[0] + (target[0] - self.position[0]) * frac,
                    self.position[1] + (target[1] - self.position[1]) * frac,
                )
            else:
                # Reached the waypoint (leftover of this tiny step is dropped)
                self.position = target
                self.next_wp += 1
                if self.next_wp >= len(self.waypoints):
                    self._new_mission()      # back at hub: start the next mission

    def _blow(self, dt):
        """One small step of wind gusts and autopilot correction, per axis.

        gust:  wanders randomly around 0 (an Ornstein-Uhlenbeck process: pulled
               back towards 0 over GUST_TIME_S, kicked by random noise, so its
               std dev stays at sigma).
        drift: moved by the gust, pulled back to the path over CORRECTION_TIME_S.
        """
        for axis in range(3):
            sigma = self.gust_sigma * (GUST_VERTICAL_RATIO if axis == 2 else 1.0)
            self.gust[axis] += (-self.gust[axis] / GUST_TIME_S * dt
                                + sigma * math.sqrt(2 * dt / GUST_TIME_S) * self.rng.gauss(0, 1))
            self.drift[axis] += (self.gust[axis] - self.drift[axis] / CORRECTION_TIME_S) * dt

    def _return_to_path(self, dt):
        """After a GPS spoof: fly the leftover displacement back to the path."""
        if any(self.spoof) or not any(self.displacement):
            self.return_rate = [0.0, 0.0]
            return
        left = math.hypot(*self.displacement)
        step = min(left, RETURN_SPEED_MS * dt)
        self.return_rate = [-RETURN_SPEED_MS * d / left for d in self.displacement]
        self.displacement = [d * (1 - step / left) for d in self.displacement]

    def actual_position(self):
        """Where the drone really is: planned path point + drift (+ spoof displacement)."""
        lat, lon = offset(self.position[0], self.position[1],
                          self.drift[0] + self.displacement[0], self.drift[1] + self.displacement[1])
        return lat, lon, self.altitude + self.drift[2]

    def perceived_position(self):
        """What the drone's GNSS says (= actual unless spoofed), before receiver noise."""
        lat, lon, alt = self.actual_position()
        lat, lon = offset(lat, lon, self.spoof[0], self.spoof[1])
        return lat, lon, alt

    def report(self, t):
        """One position report at unix time t (GPS noise added), and its ground truth."""
        rng = self.rng
        true_lat, true_lon, true_alt = self.actual_position()
        receiver_id, rss = self.radio.receive(rng, t, true_lat, true_lon, true_alt)
        self.n_msgs += 1
        msg_id = f"{self.icao24}-{self.n_msgs:06d}"
        gnss_lat, gnss_lon, _ = self.perceived_position()
        lat, lon = offset(gnss_lat, gnss_lon, rng.gauss(0, GPS_NOISE_H_M), rng.gauss(0, GPS_NOISE_H_M))
        # Ground velocity as the GNSS sees it: along the path + drift change (+ flying
        # back after a spoof). A spoofer drags the fix smoothly, so while spoofed
        # the reported velocity is the autopilot's own, consistent with the fake fix.
        h = math.radians(self.heading)
        ve = self.speed * math.sin(h) + self.gust[0] - self.drift[0] / CORRECTION_TIME_S + self.return_rate[0]
        vn = self.speed * math.cos(h) + self.gust[1] - self.drift[1] / CORRECTION_TIME_S + self.return_rate[1]
        ground_speed = math.hypot(ve, vn)
        ground_track = math.degrees(math.atan2(ve, vn)) % 360
        t = round(t, 1)
        truth = {"msg_id": msg_id, "icao24": self.icao24, "time": t,
                 "true_lat": round(true_lat, 7), "true_lon": round(true_lon, 7), "true_alt": round(true_alt, 2),
                 "tx_lat": round(true_lat, 7), "tx_lon": round(true_lon, 7), "tx_alt": round(true_alt, 2),
                 "attack_id": "", "injected": False}
        return {
            "poll_time": t,
            "api_time": t,
            "icao24": self.icao24,
            "callsign": self.callsign,
            "origin_country": None,
            "time_position": t,
            "last_contact": t,
            "longitude": round(lon, 6),
            "latitude": round(lat, 6),
            "baro_altitude": None,
            "on_ground": False,
            "velocity": round(max(0.0, ground_speed + rng.gauss(0, SPEED_NOISE_MS)), 2),
            "true_track": round((ground_track + rng.gauss(0, HEADING_NOISE_DEG)) % 360, 1),
            "vertical_rate": round(self.gust[2] - self.drift[2] / CORRECTION_TIME_S, 2),  # drift only
            "sensors": None,
            "geo_altitude": round(true_alt + rng.gauss(0, GPS_NOISE_V_M), 1),
            "squawk": None,
            "spi": False,
            "position_source": "sim_gnss",
            "msg_id": msg_id,
            "rss": rss,
            "receiver_id": receiver_id,
            "source": "sim_drone",
            "route_id": self.route_id,
            "pattern": self.pattern,
        }, truth

    def network(self, t):
        """The network's fix of this drone's modem (true position + error), or None."""
        lat, lon, _ = self.actual_position()
        return network_fix(self.rng, self.icao24, t, lat, lon)


# --- Simulation ---------------------------------------------------------------

@dataclass
class SimRun:
    reports: list = field(default_factory=list)    # what the checks see
    routes: list = field(default_factory=list)     # filed routes
    network: list = field(default_factory=list)   # independent network fixes
    truth: list = field(default_factory=list)      # ground truth per msg_id (evaluation only)
    wind_ms: float = None
    drones: list = field(default_factory=list)


def simulate(n_drones=10, duration_s=20 * 60, start_time=0.0, seed=42, wind_ms=None, hooks=None):
    """Run the simulation. wind_ms: mean wind speed (default: random in WIND_RANGE_MS).

    The clock runs in 1 s steps: a report every 2 s, a network fix every 5 s.
    hooks: optional {icao24: function(drone, t)} called every step before the drone
    moves (used by the attack injector for in-flight attacks such as GPS spoofing).
    """
    rng = random.Random(seed)                # same seed -> same traffic
    run = SimRun()
    wind = rng.uniform(*WIND_RANGE_MS)       # always drawn, so the seed gives the same traffic
    if wind_ms is not None:
        wind = wind_ms
    run.wind_ms = wind
    drones = [Drone(i + 1, rng, gust_sigma=GUST_FACTOR * wind) for i in range(n_drones)]
    run.drones = drones
    report_every = round(REPORT_INTERVAL_S)
    fix_every = round(NETWORK_INTERVAL_S)

    for drone in drones:
        # Random start offsets so drones don't all report at the same instant
        t0 = rng.uniform(0, REPORT_INTERVAL_S)
        fix_phase = rng.randrange(fix_every)
        drone.advance(t0)
        for k in range(int(duration_s - t0) + 1):
            t = start_time + t0 + k
            if hooks and drone.icao24 in hooks:
                hooks[drone.icao24](drone, t)
            if k % report_every == 0:
                rep, truth = drone.report(t)
                run.reports.append(rep)
                run.truth.append(truth)
            if k % fix_every == fix_phase:
                fix = drone.network(t)
                if fix:
                    run.network.append(fix)
            drone.advance(1.0)

    run.reports.sort(key=lambda r: r["time_position"])
    run.truth.sort(key=lambda r: r["time"])
    run.network.sort(key=lambda r: r["time"])
    run.routes = [wp for d in drones for wp in d.routes]
    return run
