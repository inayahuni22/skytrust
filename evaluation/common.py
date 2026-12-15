"""Shared helpers for the evaluation scripts."""

import random
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DATASET = ROOT / "data" / "raw" / "adsb_injection" / "Dataset.csv"
SIM_DIR = ROOT / "data" / "sim" / "honest"     # threshold data: honest runs ONLY
ATTACK_DIR = ROOT / "data" / "sim" / "attacks"
LABELS = {0: "legit", 1: "path modification", 2: "ghost aircraft", 3: "velocity drift"}
SPLIT_SEED = 7   # every split-half validation uses the same halves


def split_ids(ids, seed=SPLIT_SEED):
    """Split IDs into two fixed halves (A derives tolerances, B confirms them)."""
    ids = sorted(set(ids))
    random.Random(seed).shuffle(ids)
    return set(ids[: len(ids) // 2]), set(ids[len(ids) // 2:])


def load_mendeley():
    """Load the ADS-B injection dataset with our collectors' column names."""
    df = pd.read_csv(DATASET)
    df = df.rename(columns={"lat": "latitude", "lon": "longitude",
                            "lastposupdate": "time_position", "lastcontact": "last_contact",
                            "heading": "true_track", "vertrate": "vertical_rate",
                            "onground": "on_ground"})
    df["source"] = "mendeley_adsb"      # real aircraft -> aircraft thresholds
    return df


def load_latest_sim():
    """Reports of the most recent HONEST simulator run (data/sim/honest/<run>/)."""
    runs = sorted(p for p in SIM_DIR.glob("*") if (p / "reports.csv").exists())
    if not runs:
        raise SystemExit("No honest simulator run: run python scripts/generate_sim_traffic.py first")
    return pd.read_csv(runs[-1] / "reports.csv"), runs[-1].name


def load_sim_table(sim_name, table):
    """Another table of an honest run: routes, network, receivers (truth is for evaluation only)."""
    return pd.read_csv(SIM_DIR / sim_name / f"{table}.csv")


def load_sim_routes(sim_name):
    return load_sim_table(sim_name, "routes")


def run_check(check, df):
    """Run a check over the rows in their current order; join results onto the rows."""
    out = [check.check(row).to_dict() for row in df.to_dict("records")]
    return df.join(pd.DataFrame(out, index=df.index), rsuffix="_result")


def unique_jumps(flagged):
    """Distinct events behind a set of suspicious rows.

    Drops sticky follow-ons (evidence 'sticky') and stale re-sends
    (same ID and same time_position) so each event counts once.
    """
    sticky = flagged["sticky"] if "sticky" in flagged else pd.Series(False, index=flagged.index)
    direct = flagged[sticky != True]  # noqa: E712  (NaN means "not sticky")
    return direct.drop_duplicates(["icao24", "time_position"])


def attack_events(df, label):
    """Split rows of one attack label into events: consecutive runs per aircraft.

    Returns the rows with an 'event' column (aircraft id + run number). Expects
    df sorted by time.
    """
    d = df.sort_values(["icao24", "time"], kind="stable").copy()
    is_label = d.label == label
    run_start = is_label & ~is_label.groupby(d.icao24).shift(fill_value=False)
    d["event"] = run_start.groupby(d.icao24).cumsum()
    d = d[is_label]
    d["event"] = d.icao24 + "#" + d.event.astype(str)
    return d
