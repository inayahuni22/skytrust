"""
Validate the route check on honest simulated drones, split-half.

The corridor is DECLARED with each route (default 30 m sideways, 20 m vertical)
and the GPS allowance (10 m / 15 m) comes from GNSS error; neither is fitted
here. This script only confirms that the default gives no false alarms:

Step 1 (half A of the drones, split by ID): how far honest reports stray from
  their route, sideways and vertically. Check: p99.9 x 1.5 must stay inside
  corridor + allowance.
Step 2 (half B, never looked at in step 1): false alarms with the defaults.

Run it on a windy simulation (the strongest wind the simulator allows):
    python scripts/generate_sim_traffic.py --drones 40 --minutes 60 --wind 10
    python evaluation/validate_route.py

No attacks yet: the drift-off-route attack comes with the Week 3 injector;
until then detection is covered by tests/test_route.py.
"""

import numpy as np

from common import load_latest_sim, load_sim_routes, run_check, split_ids
from skytrust.checks.route import GPS_ALLOWANCE_H_M, GPS_ALLOWANCE_V_M, RouteCheck, load_routes

MARGIN = 1.5


def run(sim, routes, ids):
    df = sim[sim.icao24.isin(ids)].sort_values(["time_position"], kind="stable")
    return run_check(RouteCheck(routes), df)


def spread(name, values, limit):
    v = values.abs().dropna()
    p999 = np.percentile(v, 99.9)
    verdict = "inside" if p999 * MARGIN <= limit else "OUTSIDE"
    print(f"  {name}: p99 {np.percentile(v, 99):.1f}  p99.9 {p999:.1f}  max {v.max():.1f} m; "
          f"p99.9 x {MARGIN} = {p999 * MARGIN:.1f} m, {verdict} the limit of {limit:.0f} m")


def main():
    sim, name = load_latest_sim()
    route_rows = load_sim_routes(name)
    routes = load_routes(route_rows.to_dict("records"))
    corridor_h = route_rows.corridor_m.max()
    corridor_v = route_rows.corridor_v_m.max()
    half_a, half_b = split_ids(sim.icao24)
    print(f"{name}: {len(sim)} reports, {sim.icao24.nunique()} drones, {len(routes)} routes")
    print(f"limits: sideways {corridor_h:.0f} + {GPS_ALLOWANCE_H_M:.0f} m, "
          f"vertical {corridor_v:.0f} + {GPS_ALLOWANCE_V_M:.0f} m")

    print("\nSTEP 1: honest spread, half A")
    a = run(sim, routes, half_a)
    spread("sideways", a.off_route_m, corridor_h + GPS_ALLOWANCE_H_M)
    spread("vertical", a.off_altitude_m, corridor_v + GPS_ALLOWANCE_V_M)
    by_pattern = a.groupby("pattern").off_route_m.agg(lambda s: np.percentile(s, 99.9))
    print("  sideways p99.9 by pattern: " + ", ".join(f"{k} {v:.1f} m" for k, v in by_pattern.items()))

    for label, ids in (("STEP 2: false alarms, half B (held out)", half_b),
                       ("For reference: half A", half_a)):
        res = run(sim, routes, ids)
        counts = res.verdict.value_counts().to_dict()
        print(f"\n{label}: {len(res)} reports, {len(ids)} drones, verdicts {counts}")
        print(f"  sideways max {res.off_route_m.max():.1f} m, vertical max {res.off_altitude_m.abs().max():.1f} m")
        for _, r in res[res.verdict != "ok"].head(5).iterrows():
            print(f"    {r.icao24} {r.route_id}: {r.reason}")


if __name__ == "__main__":
    main()
