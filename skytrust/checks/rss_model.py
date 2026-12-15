"""
Signal-strength model for the independent-source (RSS) check.

The idea: we know where our receiver is. A real transmitter's signal gets
weaker with distance in a predictable way (in open air, 20 dB weaker every
time the distance grows tenfold). So from the position an aircraft CLAIMS, we
can predict the signal strength our receiver should measure:

    expected_rss = slope * log10(distance_m) + intercept
    residual     = measured_rss - expected_rss

The aircraft claims its position, but the receiver measures the signal itself,
so an attacker who fakes the position cannot easily fake the matching signal.

For the Mendeley dataset the receiver's location is not documented, so it is
FITTED from legit rows (evaluation/fit_receiver_rss.py, half A of the legit
aircraft, confirmed on half B). For our simulator or a real receiver the
location is known and only the curve is fitted.
"""

import numpy as np

EARTH_RADIUS_M = 6_371_000

# Physically plausible received signal strength, in dB. The dataset's units are
# undocumented (dBm or dBFS); legit values sit between -90 and -61. Anything
# outside this range is a broken measurement (e.g. +82 dB on one aircraft),
# which gives UNKNOWN, never SUSPICIOUS.
RSS_VALID_MIN = -100.0
RSS_VALID_MAX = -20.0


def is_valid_rss(rss):
    """True if rss is a number inside the plausible range."""
    try:
        value = float(rss)
    except (TypeError, ValueError):
        return False
    return RSS_VALID_MIN <= value <= RSS_VALID_MAX


def slant_range_m(lat, lon, alt_m, rx_lat, rx_lon, rx_alt_m=0.0):
    """Straight-line distance from the receiver to the claimed position, in metres.

    Flat-earth (equirectangular) approximation: below ~100 km the error is
    under 0.1%, far smaller than signal noise. Works on numbers or numpy arrays.
    """
    lat = np.asarray(lat, dtype=float)
    lon = np.asarray(lon, dtype=float)
    north = np.radians(lat - rx_lat) * EARTH_RADIUS_M
    east = np.radians(lon - rx_lon) * EARTH_RADIUS_M * np.cos(np.radians(rx_lat))
    up = np.asarray(alt_m, dtype=float) - rx_alt_m
    return np.sqrt(north ** 2 + east ** 2 + up ** 2)


def expected_rss(distance_m, slope, intercept):
    """Signal strength the curve predicts at this distance."""
    return slope * np.log10(np.maximum(distance_m, 1.0)) + intercept


def fit_curve(distance_m, rss):
    """Least-squares fit of rss = slope * log10(distance) + intercept."""
    slope, intercept = np.polyfit(np.log10(distance_m), np.asarray(rss, dtype=float), 1)
    return float(slope), float(intercept)


def _score(lat, lon, alt, rss, rx_lat, rx_lon):
    """How well rss follows distance from this candidate receiver spot.

    Correlation between log10(distance) and rss: -1 means "signal falls with
    distance perfectly", 0 means "no relationship".
    """
    d = slant_range_m(lat, lon, alt, rx_lat, rx_lon)
    return np.corrcoef(np.log10(np.maximum(d, 1.0)), rss)[0, 1]


def fit_receiver(lat, lon, alt, rss, coarse_step=0.05, fine_step=0.005, margin_deg=1.0):
    """Find the receiver location where rss best follows distance (grid search).

    1. Coarse grid (every 0.05 deg, ~5 km) over the traffic area plus a margin.
    2. Fine grid (every 0.005 deg, ~0.5 km) around the best coarse point.
    Returns (rx_lat, rx_lon, correlation).
    """
    lat, lon, alt, rss = (np.asarray(x, dtype=float) for x in (lat, lon, alt, rss))

    def search(lats, lons):
        best = (np.inf, None, None)
        for a in lats:
            for b in lons:
                c = _score(lat, lon, alt, rss, a, b)
                if c < best[0]:
                    best = (c, a, b)
        return best

    coarse = search(np.arange(lat.min() - margin_deg, lat.max() + margin_deg, coarse_step),
                    np.arange(lon.min() - margin_deg, lon.max() + margin_deg, coarse_step))
    _, a0, b0 = coarse
    fine = search(np.arange(a0 - 2 * coarse_step, a0 + 2 * coarse_step, fine_step),
                  np.arange(b0 - 2 * coarse_step, b0 + 2 * coarse_step, fine_step))
    corr, rx_lat, rx_lon = fine
    return float(rx_lat), float(rx_lon), float(corr)
