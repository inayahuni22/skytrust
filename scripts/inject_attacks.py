"""
Build an ATTACK run: fresh base traffic from a reserved seed (>= 1000), then
labelled attack events injected on top (skytrust/sim/attacks.py).

Writes to data/sim/attacks/<stamp>_s<seed>/:
  reports.csv     what the checks see (with arrival time 'time')
  routes.csv, network.csv, receivers.csv
  truth.csv       ground truth per message: attack_id, injected, true and
                  transmitter positions (evaluation only)
  events.csv      one row per attack event with all its parameters

Attack runs are for evaluation only; no threshold is ever set from them.

Usage (from the project root):
    python scripts/inject_attacks.py --seed 1001
"""

import argparse
import json
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from generate_sim_traffic import write_csv  # noqa: E402
from skytrust.sim import attacks  # noqa: E402
from skytrust.sim.drones import NETWORK_COLUMNS, REPORT_COLUMNS, ROUTE_COLUMNS, TRUTH_COLUMNS, simulate  # noqa: E402
from skytrust.sim.radio import receivers_table  # noqa: E402

ATTACK_DIR = ROOT / "data" / "sim" / "attacks"
ATTACK_SEED_MIN = 1000


def main():
    parser = argparse.ArgumentParser(description="Generate drone traffic with injected attacks.")
    parser.add_argument("--seed", type=int, required=True, help=f"base traffic seed, >= {ATTACK_SEED_MIN}")
    parser.add_argument("--drones", type=int, default=64)
    parser.add_argument("--minutes", type=float, default=60)
    parser.add_argument("--per-kind", type=int, default=8, help="events per attack type")
    parser.add_argument("--kinds", default=",".join(attacks.ALL_TYPES))
    args = parser.parse_args()
    if args.seed < ATTACK_SEED_MIN:
        raise SystemExit(f"attack runs need a seed >= {ATTACK_SEED_MIN} (lower seeds are honest threshold data)")
    kinds = args.kinds.split(",")

    start = time.time()
    duration = args.minutes * 60
    rng = random.Random(args.seed * 7919)           # attack plan: separate stream from the traffic
    icaos = [f"~d{i + 1:05d}" for i in range(args.drones)]
    plan = attacks.plan_attacks(rng, icaos, kinds, args.per_kind, start, duration)
    run = simulate(args.drones, duration, start, args.seed, hooks=attacks.gps_spoof_hooks(plan))
    attacks.inject(run, plan, rng)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out = ATTACK_DIR / f"{stamp}_s{args.seed}"
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / "reports.csv", run.reports, ["time"] + REPORT_COLUMNS)
    write_csv(out / "routes.csv", run.routes, ROUTE_COLUMNS)
    write_csv(out / "network.csv", run.network, NETWORK_COLUMNS)
    write_csv(out / "truth.csv", run.truth, TRUTH_COLUMNS)
    rx = receivers_table()
    write_csv(out / "receivers.csv", rx, list(rx[0]))
    events = [{**{k: e[k] for k in ("attack_id", "type", "icao24", "start", "end")},
               "params": json.dumps(e["params"])} for e in plan]
    write_csv(out / "events.csv", events, list(events[0]))

    injected = {}
    for t in run.truth:
        if t["injected"]:
            injected[t["attack_id"]] = injected.get(t["attack_id"], 0) + 1
    print(f"wind {run.wind_ms:.1f} m/s; {len(run.reports)} reports, {sum(injected.values())} injected/falsified "
          f"in {len(plan)} events -> {out}")
    for e in plan:
        print(f"  {e['attack_id']} {e['type']:<13} {e['icao24']} {e['end'] - e['start']:5.0f} s "
              f"{injected.get(e['attack_id'], 0):4d} msgs  {e['params']}")


if __name__ == "__main__":
    main()
