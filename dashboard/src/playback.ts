// Replay playback helpers: group a replay's reports per aircraft and answer
// "where was each aircraft, and how was it labelled, at time t?".
// Nothing here decides a label: every position and label is copied from a
// report the Python check engine already labelled. Between reports an aircraft
// stays at its last reported position (no interpolation, so no invented points).

import { useEffect, useState } from "react";
import type { Replay, Report } from "./data/types";

/** One aircraft's reports with a position, in time order. */
export interface Track {
  id: string;
  callsign: string;
  reports: Report[];
}

export function buildTracks(replay: Replay): Track[] {
  const byId = new Map<string, Report[]>();
  for (const r of replay.reports) {
    if (r.lat === null || r.lon === null) continue; // nothing to draw
    if (!byId.has(r.id)) byId.set(r.id, []);
    byId.get(r.id)!.push(r);
  }
  return replay.aircraft
    .filter((a) => byId.has(a.id))
    .map((a) => ({
      id: a.id,
      callsign: a.callsign,
      reports: byId.get(a.id)!.sort((x, y) => x.t - y.t),
    }));
}

/** Index of the last report at or before t, or -1 if none yet (binary search). */
function lastIndexAtOrBefore(reports: Report[], t: number): number {
  let lo = 0;
  let hi = reports.length - 1;
  let found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (reports[mid].t <= t) {
      found = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  return found;
}

/** What the map shows for one aircraft at time t. */
export interface AircraftState {
  id: string;
  callsign: string;
  current: Report; // latest report at or before t
  trail: Report[]; // reports in the last `trailS` seconds, oldest first, ending at `current`
}

/**
 * Snapshot of every aircraft at time t. An aircraft with no report yet, or whose
 * last report is older than `staleS`, is left off the map (it has gone quiet).
 */
export function snapshotAt(tracks: Track[], t: number, trailS = 60, staleS = 10): AircraftState[] {
  const out: AircraftState[] = [];
  for (const track of tracks) {
    const i = lastIndexAtOrBefore(track.reports, t);
    if (i < 0) continue;
    const current = track.reports[i];
    if (t - current.t > staleS) continue;
    let start = i;
    while (start > 0 && track.reports[start - 1].t >= t - trailS) start -= 1;
    out.push({ id: track.id, callsign: track.callsign, current, trail: track.reports.slice(start, i + 1) });
  }
  return out;
}

/**
 * A looping clock for replays: returns the replay time in seconds, running at
 * `speed`x real time and wrapping back to 0 after `durationS`.
 */
export function useLoopClock(durationS: number, speed = 1, tickMs = 250): number {
  const [t, setT] = useState(0);
  useEffect(() => {
    const startedAt = performance.now();
    const id = window.setInterval(() => {
      const elapsedS = ((performance.now() - startedAt) / 1000) * speed;
      setT(durationS > 0 ? elapsedS % durationS : 0);
    }, tickMs);
    return () => window.clearInterval(id);
  }, [durationS, speed, tickMs]);
  return t;
}
