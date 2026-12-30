// Replay playback helpers: group a replay's reports per aircraft and answer
// "where was each aircraft, and how was it labelled, at time t?".
// Nothing here decides a label: every position and label is copied from a
// report the Python check engine already labelled. Between reports an aircraft
// stays at its last reported position (no interpolation, so no invented points).

import { useCallback, useEffect, useRef, useState } from "react";
import type { Label, Replay, Report } from "./data/types";

/**
 * One transmitter's reports with a position, in time order. Usually one per
 * aircraft ID. In clone and replay attacks a second transmitter sends under
 * the victim's ID alongside the real drone; drawing both as one track would
 * zigzag between them, so the attacker's reports get their own track. Which
 * report came from which transmitter is the evaluation's ground-truth tag
 * (`truth`), used for drawing only: labels still come from the check engine.
 */
export interface Track {
  key: string; // unique per track: the ID, or "<ID>#attacker"
  id: string;
  callsign: string;
  transmitter: "aircraft" | "attacker";
  reports: Report[];
}

/** What buildTracks needs: a replay, or the live feed's buffer (attack null, no truth tags). */
export type TrackSource = Pick<Replay, "attack" | "reports" | "aircraft">;

/** True if the victim's ID has honest and injected reports during the attack (two transmitters). */
export function hasSecondTransmitter(replay: TrackSource): boolean {
  const a = replay.attack;
  if (!a) return false;
  let honest = false;
  let injected = false;
  for (const r of replay.reports) {
    if (r.id !== a.victim || r.t < a.start || r.t > a.end) continue;
    if (r.truth === "honest") honest = true;
    if (r.truth === "injected") injected = true;
  }
  return honest && injected;
}

/**
 * `useTruth` false draws every report under one ID as one track, which is what
 * SkyTrust itself receives (the Attack lab's "Ground truth" toggle).
 */
export function buildTracks(replay: TrackSource, useTruth = true): Track[] {
  const split = useTruth && hasSecondTransmitter(replay);
  const victim = replay.attack?.victim;
  const byKey = new Map<string, Report[]>();
  for (const r of replay.reports) {
    if (r.lat === null || r.lon === null) continue; // nothing to draw
    const key = split && r.id === victim && r.truth === "injected" ? `${r.id}#attacker` : r.id;
    if (!byKey.has(key)) byKey.set(key, []);
    byKey.get(key)!.push(r);
  }
  const tracks: Track[] = [];
  for (const a of replay.aircraft) {
    for (const transmitter of ["aircraft", "attacker"] as const) {
      const key = transmitter === "aircraft" ? a.id : `${a.id}#attacker`;
      const reports = byKey.get(key);
      if (!reports) continue;
      tracks.push({ key, id: a.id, callsign: a.callsign, transmitter, reports: reports.sort((x, y) => x.t - y.t) });
    }
  }
  return tracks;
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
  key: string;
  id: string;
  callsign: string;
  transmitter: Track["transmitter"];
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
    out.push({
      key: track.key,
      id: track.id,
      callsign: track.callsign,
      transmitter: track.transmitter,
      current,
      trail: track.reports.slice(start, i + 1),
    });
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

export const SPEEDS = [1, 4, 16] as const;
export type Speed = (typeof SPEEDS)[number];

/**
 * A play-once clock for the Attack lab: replay time t in seconds, running at
 * `speed`x real time while playing, stopping at the end. `seek` jumps to any
 * time; pressing play at the end starts again from 0.
 */
export function usePlayer(durationS: number, initialSpeed: Speed = 4, tickMs = 100) {
  const [t, setT] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [speed, setSpeed] = useState<Speed>(initialSpeed);

  // Advance by the real time since the last tick (not a fixed step), so a
  // slow tick doesn't slow the replay down.
  useEffect(() => {
    if (!playing) return;
    let last = performance.now();
    const id = window.setInterval(() => {
      const now = performance.now();
      const dt = ((now - last) / 1000) * speed;
      last = now;
      setT((prev) => Math.min(prev + dt, durationS));
    }, tickMs);
    return () => window.clearInterval(id);
  }, [playing, speed, durationS, tickMs]);

  // Stop at the end instead of looping, so the final state stays on screen.
  useEffect(() => {
    if (t >= durationS) setPlaying(false);
  }, [t, durationS]);

  const seek = useCallback((to: number) => setT(Math.max(0, Math.min(to, durationS))), [durationS]);
  const toggle = useCallback(() => {
    if (!playing && t >= durationS) setT(0);
    setPlaying(!playing);
  }, [playing, t, durationS]);

  return { t, playing, speed, setSpeed, seek, toggle };
}

/**
 * `value`, updated at most once per `everyMs` while `active`; exact when not.
 * Keeps the Attack lab's text panel readable while the map plays smoothly.
 */
export function useThrottled<T>(value: T, active: boolean, everyMs = 1000): T {
  const latest = useRef(value);
  const [held, setHeld] = useState(value);
  useEffect(() => {
    latest.current = value;
    if (!active) setHeld(value); // so playing resumes from what was on screen
  }, [value, active]);
  useEffect(() => {
    if (!active) return;
    const id = window.setInterval(() => setHeld(latest.current), everyMs);
    return () => window.clearInterval(id);
  }, [active, everyMs]);
  return active ? held : value;
}

/**
 * A track's labels over time as runs, for the scrubber lanes: each report
 * colours the time until the next report (at most `holdS` seconds, so a gap
 * in the feed shows as a gap), and neighbours with the same label merge.
 */
export function labelRuns(reports: Report[], holdS = 3): { start: number; end: number; label: Label }[] {
  const runs: { start: number; end: number; label: Label }[] = [];
  reports.forEach((r, i) => {
    const next = reports[i + 1];
    const end = next ? Math.min(next.t, r.t + holdS) : r.t + holdS;
    const last = runs[runs.length - 1];
    if (last && last.label === r.label && last.end >= r.t) last.end = end;
    else runs.push({ start: r.t, end, label: r.label });
  });
  return runs;
}

/** Latest report at or before t (no staleness cut-off), or null. */
export function reportAt(track: Track, t: number): Report | null {
  const i = lastIndexAtOrBefore(track.reports, t);
  return i < 0 ? null : track.reports[i];
}
