// TypeScript shapes of the JSON the Python side exports.
// The source of truth is skytrust/serialize.py and scripts/export_dashboard.py:
// if those change, change these. The dashboard only DISPLAYS these values;
// it never computes a label, a reason or a severity itself.

export const SCHEMA = 1;

/** The 8 checks, in the order of the one-letter verdict code `v`. */
export type CheckName =
  | "movement"
  | "dynamics"
  | "kinematics"
  | "rss"
  | "route"
  | "network"
  | "timestamp"
  | "duplicate_id";

/** Combiner output label for one report. */
export type Label = "trusted" | "trusted_consistent" | "unknown" | "suspicious";

/** Evaluation ground truth, added after the checks ran. Absent for live data. */
export type ReportTruth = "honest" | "injected" | "after_attack";

/** One position report after every check ran (serialize.report_entry). */
export interface Report {
  t: number; // seconds since the replay's t0
  id: string; // icao24
  lat: number | null;
  lon: number | null;
  alt: number | null;
  label: Label;
  v: string; // one letter per check: O ok, U unknown, S suspicious
  reasons?: Partial<Record<CheckName, string>>;
  combined?: string;
  truth?: ReportTruth;
}

/** Display-only alert episode (serialize.alert_episodes). */
export interface Episode {
  id: string;
  start: number;
  end: number;
  reports: number;
  onset_checks: CheckName[];
  checks: CheckName[];
  severity: "high" | "medium";
  truth?: "attack" | "after_attack" | "false_alarm";
}

// ---------- map.json ----------

export interface MapLayers {
  schema: number;
  bbox: { lat: [number, number]; lon: [number, number] };
  receivers: { id: string; lat: number; lon: number; range_m: number }[];
  no_fly_zones: { name: string; lat: number; lon: number; radius_m: number }[];
  labels: Record<Label, string>; // display text per label
  checks: CheckName[];
}

// ---------- replays/index.json + replays/<id>.json ----------

export type Outcome = "clean" | "caught" | "missed";

export interface ReplayIndexEntry {
  id: string;
  title: string;
  type: string;
  posthoc: boolean;
  outcome: Outcome;
  delay_s: number | null;
  summary: string;
  file: string; // relative to data/, e.g. "replays/jump.json"
  duration_s: number;
  drones: number;
  attack_id: string | null;
  run: string;
}

export interface Aircraft {
  id: string;
  callsign: string;
  kind: string; // "drone"
  role: string; // "victim" | "clean"
  routes: string[];
}

export interface Route {
  corridor_m: number;
  points: [number, number][]; // [lat, lon]
}

export interface ReplayAttack {
  attack_id: string;
  type: string;
  variant: string;
  params: Record<string, number>;
  start: number;
  end: number;
  victim: string;
}

export interface Replay {
  schema: number;
  id: string;
  type: string;
  title: string;
  posthoc: boolean;
  summary: string;
  source: { run: string; seed: number; rules: string };
  t0: number; // unix seconds of t = 0
  duration_s: number;
  checks: CheckName[];
  aircraft: Aircraft[];
  routes: Record<string, Route>;
  attack: ReplayAttack | null;
  /** Timeline markers: attack_start, attack_end, first_caught, first_after_attack_flag. */
  events: { t: number; kind: string }[];
  outcome: {
    caught?: boolean;
    delay_s?: number | null;
    checks?: CheckName[];
    after_attack_flags?: number; // Suspicious reports after the attack ended (the jump back)
    why?: string; // missed events only: why no check could see it (from NOTES.md)
    suspicious_reports?: number; // clean replay only
  } | null;
  reports: Report[];
  episodes: Episode[];
}

// ---------- results.json ----------

export type PerCheck = Record<CheckName, number>;

/** What an attack's size is compared with: a check's frozen tolerance, in metres. */
export interface Tolerance {
  check: CheckName;
  m: number;
}

export interface TypeRow {
  type: string;
  name: string;
  events: number;
  caught: number;
  caught_preregistered: number;
  delay_median_s: number | null;
  delay_max_s: number | null;
  per_check: PerCheck;
  tolerance: Tolerance | null; // null: no size tolerance applies (clone, replay)
  predicted?: { caught: number[]; delay: string };
  prediction_held?: boolean;
  caught_rule_off?: number;
}

export interface EventRow {
  run: string;
  seed: number;
  attack_id: string;
  type: string;
  variant: string;
  size_m: number | null;
  duration_s: number;
  caught: boolean;
  delay_s: number | null;
  checks: CheckName[];
}

export interface FalseAlarms {
  honest_messages: number;
  clean_drone_messages: number;
  suspicious: number;
  cases: {
    run: string;
    id: string;
    clean_drone: boolean;
    seconds_before_attack: number;
    reason: string;
  }[];
}

export interface Results {
  schema: number;
  provenance: {
    headline_seeds: number[];
    posthoc_seeds: number[];
    thresholds_frozen: string;
    predictions_committed: string;
    caught_definition: string;
    checks: CheckName[];
  };
  headline: {
    source_predictions: string;
    types: TypeRow[];
    events: EventRow[];
    false_alarms: FalseAlarms;
  };
  misses: {
    source_why: string;
    events: (Omit<EventRow, "caught" | "delay_s" | "checks"> & { why: string })[];
  };
  posthoc: {
    source: string;
    what: string;
    rule_off: Record<string, number>;
    rule_on_other_types: number;
    types: TypeRow[];
    events: EventRow[];
    false_alarms: FalseAlarms;
  };
  recovery_test: {
    source: string;
    rows: { metric: string; predicted: string; result: string; held: boolean }[];
    summary: string;
  };
  aircraft: {
    source: string;
    note: string;
    attacks: { type: string; events: number; caught: number; caught_realistic?: number; note?: string }[];
    false_alarms: {
      aircraft: number;
      of_aircraft: number;
      rows: number;
      split: string;
      note: string;
    };
  };
}

// ---------- local API only (GET /api/health, GET /api/live) ----------

/** Which live source the local API runs (skytrust/live.py describe). */
export interface LiveInfo {
  source: "sim" | "adsb";
  label: string;
  attack: string | null; // sim only: SKYTRUST_ATTACK
  seed: number | null;
}

export interface Health {
  status: string;
  schema: number;
  replays: number;
  live: LiveInfo;
}

/** One /api/live response (skytrust/live.py LiveFeed.frame). Times are on the feed clock (t0 + t). */
export interface LiveFrame {
  schema: number;
  source: "sim" | "adsb";
  label: string;
  t0: number;
  now: number; // pass back as `since`
  history_s: number;
  stale_s: number;
  poll_s: number;
  ended: boolean;
  aircraft: Aircraft[];
  active: string[]; // ids heard in the last stale_s (the server decides who has gone quiet)
  routes: Record<string, Route>;
  attack: { type: string; victim: string; params: Record<string, number | boolean>; start: number; end: number } | null;
  status: {
    poll_interval_s: number;
    daily_cap: number;
    requests_today: number;
    last_poll: number | null;
    next_poll_in_s: number | null;
    aircraft_in_box: number | null;
    error: string | null;
  } | null;
  reports: Report[]; // same shape as a replay's reports, without `truth`
}
