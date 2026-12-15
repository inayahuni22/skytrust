"""
Fit the receiver location and signal curve for the RSS check, and derive its
tolerances with a split-half method. Legit rows (label 0) only.

Step 1 (fit, half A): grid-search the receiver location where rss best follows
  log10(distance), then fit  rss = slope * log10(distance) + intercept.
Step 2 (confirm, half B): fit half B on its own; its receiver should land
  within a few km of A's and its slope should be similar. Then apply A's fit
  to B: the residuals should centre on 0.
Step 3 (tolerances, half A, nothing flagged yet):
  - step:  each report's residual vs the median residual of the same aircraft
           over the previous 60 s; the statistic is the SMALLER of two
           consecutive shifts in the same direction (the check needs 2 reports
           in a row). Tolerance = p99.9 x 1.5, rounded up to 0.5 dB.
  - track: slope of rss vs log10(distance) over the last 300 s, only when the
           distance changed by >= 0.15 decade (x1.41). Deviation = slope minus
           the fitted slope (positive = flatter than physics). Threshold =
           fitted slope + p99.9 deviation x 1.5, rounded up to 1 dB/decade.
Step 4 (confirm, half B): count how often B goes over A's tolerances.

Attack rows are never used here. Their results come from evaluation/validate_rss.py.

Usage (from the project root):
    python evaluation/fit_receiver_rss.py
"""

import math

import numpy as np
import pandas as pd

from common import load_mendeley, split_ids
from skytrust.checks.rss_model import (expected_rss, fit_curve, fit_receiver,
                                       is_valid_rss, slant_range_m)

MARGIN = 1.5
MAX_POSITION_AGE_S = 15.0   # one missed 10 s update + rounding
BASELINE_S = 60.0           # step: compare with the aircraft's own last 60 s
MIN_BASELINE = 3            # reports needed in that window
TRACK_S = 300.0             # track: window for the slope
MIN_TRACK_POINTS = 10
MIN_LOG_RANGE = 0.15        # distance must change by x10^0.15 = x1.41


def usable(df):
    """Rows the RSS check would compare; prints how many each rule drops."""
    d = df.sort_values(["icao24", "time"], kind="stable").copy()
    d["alt"] = d.geoaltitude.fillna(d.baroaltitude)
    rules = {
        "on the ground": d.on_ground == True,  # noqa: E712
        "no position or altitude": d[["latitude", "longitude", "alt"]].isna().any(axis=1),
        "rss missing or invalid": ~d.rss.map(is_valid_rss),
        "position older than 15 s": (d.time - d.time_position).isna()
                                    | (d.time - d.time_position > MAX_POSITION_AGE_S),
        "rss repeats previous value": d.groupby("icao24").rss.shift() == d.rss,
    }
    keep = pd.Series(True, index=d.index)
    for name, bad in rules.items():
        print(f"    dropped, {name}: {(keep & bad).sum()}")
        keep &= ~bad
    print(f"    usable: {keep.sum()} of {len(d)} rows, {d[keep].icao24.nunique()} aircraft")
    return d[keep]


def add_residuals(d, rx_lat, rx_lon, slope, intercept):
    d = d.copy()
    d["dist_m"] = slant_range_m(d.latitude, d.longitude, d.alt, rx_lat, rx_lon)
    d["residual"] = d.rss - expected_rss(d.dist_m, slope, intercept)
    return d


def step_stats(d):
    """Per report: shift vs own last 60 s, and the 2-in-a-row statistic."""
    rows = []
    for icao, g in d.groupby("icao24"):
        t, r = g.time.to_numpy(float), g.residual.to_numpy(float)
        prev_shift = math.nan
        for i in range(len(g)):
            base = r[(t >= t[i] - BASELINE_S) & (t < t[i])]
            shift = r[i] - np.median(base) if len(base) >= MIN_BASELINE else math.nan
            # The check flags only if this AND the previous report are both over
            # the tolerance in the same direction, so what matters is the smaller one.
            if not math.isnan(shift) and not math.isnan(prev_shift) and shift * prev_shift > 0:
                pair = min(abs(shift), abs(prev_shift))
            else:
                pair = 0.0 if not math.isnan(shift) else math.nan
            rows.append((icao, t[i], shift, pair))
            prev_shift = shift
    return pd.DataFrame(rows, columns=["icao24", "time", "shift", "pair"])


def track_stats(d):
    """Per report: slope of rss vs log10(distance) over the last 300 s, if testable."""
    rows = []
    for icao, g in d.groupby("icao24"):
        t = g.time.to_numpy(float)
        x = np.log10(g.dist_m.to_numpy(float))
        y = g.rss.to_numpy(float)
        for i in range(len(g)):
            w = (t > t[i] - TRACK_S) & (t <= t[i])
            if w.sum() >= MIN_TRACK_POINTS and x[w].max() - x[w].min() >= MIN_LOG_RANGE:
                rows.append((icao, t[i], np.polyfit(x[w], y[w], 1)[0]))
    return pd.DataFrame(rows, columns=["icao24", "time", "slope"])


def pct(s, q):
    return float(np.percentile(s, q))


def main():
    df = load_mendeley()
    legit = df[df.label == 0]
    half_a, half_b = split_ids(legit.icao24)
    print("Usable legit rows, half A:")
    a = usable(legit[legit.icao24.isin(half_a)])
    print("Usable legit rows, half B:")
    b = usable(legit[legit.icao24.isin(half_b)])

    print("\n" + "=" * 70 + "\nSTEP 1: receiver and curve from half A\n" + "=" * 70)
    rx_lat, rx_lon, corr = fit_receiver(a.latitude, a.longitude, a.alt, a.rss)
    dist_a = slant_range_m(a.latitude, a.longitude, a.alt, rx_lat, rx_lon)
    slope, intercept = fit_curve(dist_a, a.rss)
    print(f"  receiver: {rx_lat:.3f} N, {rx_lon:.3f} E   (correlation {corr:.3f})")
    print(f"  curve: rss = {slope:.2f} * log10(distance_m) + {intercept:.2f}"
          f"   (open air: -20 dB per decade)")
    print(f"  distances: p1 {pct(dist_a, 1) / 1e3:.1f} km, median {pct(dist_a, 50) / 1e3:.1f} km, "
          f"p99 {pct(dist_a, 99) / 1e3:.1f} km")
    a = add_residuals(a, rx_lat, rx_lon, slope, intercept)

    print("\n" + "=" * 70 + "\nSTEP 2: confirm on half B\n" + "=" * 70)
    b_lat, b_lon, b_corr = fit_receiver(b.latitude, b.longitude, b.alt, b.rss)
    b_slope, b_int = fit_curve(slant_range_m(b.latitude, b.longitude, b.alt, b_lat, b_lon), b.rss)
    apart_km = slant_range_m(b_lat, b_lon, 0.0, rx_lat, rx_lon) / 1e3
    print(f"  half B on its own: {b_lat:.3f} N, {b_lon:.3f} E (corr {b_corr:.3f}), "
          f"{apart_km:.1f} km from A's; slope {b_slope:.2f}, intercept {b_int:.2f}")
    b = add_residuals(b, rx_lat, rx_lon, slope, intercept)
    print(f"  A's fit applied to B: residual median {b.residual.median():+.2f} dB, "
          f"|residual| p99 {pct(b.residual.abs(), 99):.1f} dB")

    print("\n" + "=" * 70 + "\nSTEP 3: tolerances from half A\n" + "=" * 70)
    sa = step_stats(a)
    single, pair = sa["shift"].dropna().abs(), sa["pair"].dropna()
    step_tol = math.ceil(pct(pair, 99.9) * MARGIN * 2) / 2
    print(f"  step: {len(single)} reports with a 60 s baseline ({sa['shift'].isna().sum()} without)")
    print(f"    single-report |shift|  p99 {pct(single, 99):.2f}  p99.9 {pct(single, 99.9):.2f}"
          f"  max {single.max():.2f} dB")
    print(f"    2-in-a-row statistic   p99 {pct(pair, 99):.2f}  p99.9 {pct(pair, 99.9):.2f}"
          f"  max {pair.max():.2f} dB")
    print(f"    -> step tolerance {step_tol:.1f} dB")

    ta = track_stats(a)
    dev = ta.slope - slope
    track_max_slope = slope + math.ceil(pct(dev, 99.9) * MARGIN)
    print(f"  track: {len(ta)} testable windows on {ta.icao24.nunique()} aircraft "
          f"(overlapping windows: far fewer independent samples)")
    print(f"    window slope p0.1 {pct(ta.slope, 0.1):.1f}  p50 {pct(ta.slope, 50):.1f}  "
          f"p99.9 {pct(ta.slope, 99.9):.1f}  max {ta.slope.max():.1f} dB/decade")
    print(f"    deviation (flatter than fit) p99.9 {pct(dev, 99.9):.1f} -> threshold: flag if slope > "
          f"{slope:.2f} + {math.ceil(pct(dev, 99.9) * MARGIN)} = {track_max_slope:.1f} dB/decade")
    if track_max_slope >= -1:
        print(f"    NOTE: threshold is at or above 0 ({track_max_slope:.1f}): a flat signal (slope ~0)")
        print("    would pass, so this sub-check cannot tell a flat ghost from honest windows")
        print("    at this noise level. Recorded, not tuned (see NOTES.md).")

    print("\n" + "=" * 70 + "\nSTEP 4: half B against A's tolerances\n" + "=" * 70)
    sb, tb = step_stats(b), track_stats(b)
    over = sb[sb.pair > step_tol]
    print(f"  step: {len(over)} of {sb.pair.notna().sum()} reports over {step_tol} dB "
          f"on {over.icao24.nunique()} aircraft; 2-in-a-row p99.9 {pct(sb.pair.dropna(), 99.9):.2f}, "
          f"max {sb.pair.max():.2f}")
    flat = tb[tb.slope > track_max_slope]
    print(f"  track: {len(flat)} of {len(tb)} windows flatter than {track_max_slope:.1f} "
          f"on {flat.icao24.nunique()} aircraft; slope max {tb.slope.max():.1f}")

    print("\nConstants for skytrust/checks/rss.py:")
    print(f"  RECEIVER = ({rx_lat:.3f}, {rx_lon:.3f})")
    print(f"  CURVE = ({slope:.2f}, {intercept:.2f})")
    print(f"  STEP_TOL_DB = {step_tol:.1f}")
    print(f"  TRACK_MAX_SLOPE = {track_max_slope:.1f}")


if __name__ == "__main__":
    main()
