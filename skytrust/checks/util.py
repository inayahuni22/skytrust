"""Small helpers shared by several checks."""

import math


def is_missing(value):
    """True for None, NaN or empty strings (pandas gives NaN for empty cells)."""
    if value is None or value == "":
        return True
    try:
        return math.isnan(float(value))
    except (TypeError, ValueError):
        return True


def vehicle_class(report):
    """Which threshold profile to use. Simulated drones by source; everything else is an aircraft."""
    return "drone" if report.get("source") == "sim_drone" else "aircraft"


def angle_diff(a, b):
    """Smallest difference between two compass angles, in degrees (0-180)."""
    return abs((b - a + 180) % 360 - 180)
