"""
Simulated radio side of drone traffic: our receivers, signal strength, and the
network-position (telecom) feed. All MODELLING ASSUMPTIONS (see NOTES.md).

Remote ID broadcast = the drone's OWN claim (position, velocity). Our ground
receivers pick it up and measure its signal strength (rss). Two kinds of
evidence the sender does not control:
  - rss: depends on where the transmitter REALLY is and its power.
  - network position: the mobile network locates the drone's modem (true
    position + error), on its own clock. A transmitter that is not the drone's
    registered modem (a clone, a replay) gets no network fix.

Signal model (log-distance path loss):
    rss = RSS_AT_1M + receiver gain - 10 * PATH_LOSS_EXP * log10(distance_m)
          + transmitter power offset + shadowing + noise
  - exponent 2.5 (-25 dB per decade): worse than free space (2.0), because
    drones fly low and the ground reflects
  - per-transmitter power offset: std dev 2 dB (measured on aircraft: 2.2)
  - shadowing: slowly varying (buildings, antenna angle), std dev 2 dB, ~5 s
  - noise: std dev 1 dB per measurement
  - 5 receivers, one at each launch hub, 10 m up, range 2 km (short-range
    Bluetooth/Wi-Fi broadcast). Out of range: no rss. The nearest receiver
    in range reports.
Network feed: one fix every 5 s, error 35 m std dev per axis (~50 m rms
horizontal), 2% of fixes missing.
"""

import math

M_PER_DEG_LAT = 111_320.0

# id -> (lat, lon, antenna height m, gain offset dB). Gains: fixed hardware differences.
RECEIVERS = {
    "RX1": (25.135, 55.230, 10.0, +0.8),    # Al Quoz
    "RX2": (25.060, 55.220, 10.0, -1.2),    # Al Barsha South
    "RX3": (25.120, 55.385, 10.0, +0.3),    # Silicon Oasis
    "RX4": (25.185, 55.270, 10.0, +1.5),    # Business Bay
    "RX5": (24.985, 55.170, 10.0, -0.6),    # Dubai Investments Park
}
RSS_AT_1M_DB = -15.0
PATH_LOSS_EXP = 2.5
RANGE_M = 2000.0
TX_POWER_STD_DB = 2.0
SHADOW_STD_DB = 2.0
SHADOW_TIME_S = 5.0
NOISE_DB = 1.0

NETWORK_INTERVAL_S = 5.0
NETWORK_ERR_M = 35.4            # per axis -> ~50 m rms horizontal
NETWORK_DROPOUT = 0.02


def distance_to_receiver(lat, lon, alt, rx):
    rx_lat, rx_lon, rx_alt, _ = rx
    north = (lat - rx_lat) * M_PER_DEG_LAT
    east = (lon - rx_lon) * M_PER_DEG_LAT * math.cos(math.radians(rx_lat))
    return math.sqrt(north ** 2 + east ** 2 + (alt - rx_alt) ** 2)


class Transmitter:
    """One radio transmitter (a drone, or an attacker's ground station)."""

    def __init__(self, rng, power_offset_db=None):
        self.offset = rng.gauss(0, TX_POWER_STD_DB) if power_offset_db is None else power_offset_db
        self.shadow = rng.gauss(0, SHADOW_STD_DB)
        self.last_t = None

    def receive(self, rng, t, lat, lon, alt):
        """(receiver_id, rss) as measured by the nearest receiver in range, else (None, None)."""
        # Shadowing drifts slowly (Ornstein-Uhlenbeck, std dev SHADOW_STD_DB)
        if self.last_t is not None and t > self.last_t:
            a = math.exp(-(t - self.last_t) / SHADOW_TIME_S)
            self.shadow = a * self.shadow + SHADOW_STD_DB * math.sqrt(1 - a * a) * rng.gauss(0, 1)
        self.last_t = t
        noise = rng.gauss(0, NOISE_DB)

        best = min(RECEIVERS, key=lambda r: distance_to_receiver(lat, lon, alt, RECEIVERS[r]))
        d = distance_to_receiver(lat, lon, alt, RECEIVERS[best])
        if d > RANGE_M:
            return None, None
        gain = RECEIVERS[best][3]
        rss = (RSS_AT_1M_DB + gain - 10 * PATH_LOSS_EXP * math.log10(max(d, 1.0))
               + self.offset + self.shadow + noise)
        return best, round(rss, 2)


def network_fix(rng, icao24, t, lat, lon):
    """The network's position fix for a registered modem, or None (dropout)."""
    err_n, err_e = rng.gauss(0, NETWORK_ERR_M), rng.gauss(0, NETWORK_ERR_M)
    if rng.random() < NETWORK_DROPOUT:
        return None
    return {"icao24": icao24, "time": round(t, 1),
            "latitude": round(lat + err_n / M_PER_DEG_LAT, 6),
            "longitude": round(lon + err_e / (M_PER_DEG_LAT * math.cos(math.radians(lat))), 6)}


def receivers_table():
    return [{"receiver_id": k, "latitude": v[0], "longitude": v[1], "altitude": v[2], "range_m": RANGE_M}
            for k, v in RECEIVERS.items()]
