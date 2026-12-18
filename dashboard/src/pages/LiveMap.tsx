// Live map. The deployed demo has no live feed, so this page loops the clean
// replay (ten drones on their filed routes, no attack) at real-time speed.
// Every dot colour and label comes from the Python check engine's report;
// the page only picks which moment of the replay to show.

import { useMemo } from "react";

import { dataSource } from "../data";
import type { Label, MapLayers, Replay } from "../data/types";
import { useAsync } from "../useAsync";
import { Loaded } from "../components/ui";
import { AirspaceMap } from "../components/AirspaceMap";
import { LABEL_HEX, LABEL_TEXT } from "../labels";
import { buildTracks, snapshotAt, useLoopClock } from "../playback";

const TRAIL_S = 60;

async function loadLive(): Promise<{ map: MapLayers; clean: Replay }> {
  const [map, clean] = await Promise.all([dataSource.getMap(), dataSource.getReplay("clean")]);
  return { map, clean };
}

/** "HH:MM:SS" in UTC for a unix time in seconds. */
function utc(unixS: number): string {
  return new Date(unixS * 1000).toISOString().slice(11, 19);
}

/** "MM:SS" for a duration in seconds. */
function mmss(s: number): string {
  const m = Math.floor(s / 60);
  return `${String(m).padStart(2, "0")}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
}

function InlineLegend() {
  const order: Label[] = ["trusted", "trusted_consistent", "unknown", "suspicious"];
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px]">
      {order.map((l) => (
        <span key={l} className="flex items-center gap-1.5" style={{ color: LABEL_HEX[l] }}>
          <span className="h-1.5 w-1.5 rounded-full" style={{ background: LABEL_HEX[l] }} />
          {LABEL_TEXT[l]}
        </span>
      ))}
    </div>
  );
}

function LabelBadge({ label }: { label: Label }) {
  const c = LABEL_HEX[label];
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded border px-1.5 py-0.5 text-[11px] font-medium"
      style={{ color: c, borderColor: `${c}66`, background: `${c}14` }}
    >
      <span className="h-1.5 w-1.5 rounded-full" style={{ background: c }} />
      {LABEL_TEXT[label]}
    </span>
  );
}

function LiveView({ map, clean }: { map: MapLayers; clean: Replay }) {
  const tracks = useMemo(() => buildTracks(clean), [clean]);
  const t = useLoopClock(clean.duration_s);
  const aircraft = snapshotAt(tracks, t, TRAIL_S);
  const zones = map.no_fly_zones.map((z) => z.name).join(" and ");

  return (
    <>
      {/* Page header, as in the prototype: breadcrumb, title, sub, status on the right. */}
      <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="font-mono text-[10px] uppercase tracking-[0.18em] text-ink-500">
            Airspace operations / Live traffic
          </div>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-ink-100">Live map</h1>
          <p className="mt-0.5 text-sm text-ink-300">Dubai airspace · trust labels for every position report</p>
        </div>
        <div className="flex items-center gap-2 rounded-md border border-ink-700 bg-ink-900 px-3 py-2 font-mono text-xs text-ink-300">
          <svg width="10" height="10" viewBox="0 0 10 10" className="text-trusted" aria-hidden>
            <path d="M1 0.5v9l8-4.5z" fill="currentColor" />
          </svg>
          <span>Clean replay · loop</span>
          <span className="text-ink-500">|</span>
          <span className="text-ink-100">{mmss(t)}</span>
          <span className="text-ink-500">/ {mmss(clean.duration_s)}</span>
        </div>
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
        {/* Map column */}
        <section className="min-w-0">
          <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-ink-100">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="text-ink-300" aria-hidden>
                <path d="M12 21s-7-6.2-7-12a7 7 0 0 1 14 0c0 5.8-7 12-7 12z" />
                <circle cx="12" cy="9" r="2.5" />
              </svg>
              Dubai airspace
            </h2>
            <InlineLegend />
          </div>
          <div className="h-[clamp(360px,62vh,640px)] overflow-hidden rounded-lg border border-ink-700">
            <AirspaceMap layers={map} replay={clean} aircraft={aircraft} labels={map.labels} />
          </div>
          <div className="mt-2 flex flex-wrap justify-between gap-2 text-[11px] text-ink-500">
            <span>
              {zones} no-fly zones (red) · {map.receivers.length} receivers (grey rings) · dashed lines are filed routes ·
              trails show the last {TRAIL_S} s
            </span>
            <span className="font-mono">{aircraft.length} tracked drones</span>
          </div>
        </section>

        {/* Tracked aircraft, styled like the prototype's alert list. */}
        <section>
          <div className="mb-2.5 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-ink-100">Tracked aircraft</h2>
            <span className="font-mono text-[11px] text-ink-500">{aircraft.length} in view</span>
          </div>
          <ul className="max-h-[clamp(360px,62vh,640px)] divide-y divide-ink-700 overflow-y-auto border-y border-ink-700 pr-1">
            {aircraft.map((a) => (
              <li key={a.id} className="py-3">
                <div className="flex items-center justify-between">
                  <LabelBadge label={a.current.label} />
                  <span className="font-mono text-[11px] text-ink-500">{utc(clean.t0 + a.current.t)} UTC</span>
                </div>
                <div className="mt-1.5 font-mono text-xs font-semibold text-ink-100">{a.id}</div>
                <div className="mt-0.5 text-xs text-ink-300">
                  {a.callsign}
                  {a.current.alt !== null && <span className="text-ink-500"> · {Math.round(a.current.alt)} m</span>}
                  <span className="text-ink-500">
                    {" "}· {a.current.lat!.toFixed(4)}, {a.current.lon!.toFixed(4)}
                  </span>
                </div>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-[11px] leading-relaxed text-ink-500">
            Labels come from the Python check engine; this page only displays them. Unknown means missing
            evidence, not an attack.
          </p>
        </section>
      </div>

      <footer className="mt-6 flex flex-wrap justify-between gap-2 border-t border-ink-700 pt-3 font-mono text-[10px] uppercase tracking-wider text-ink-500">
        <span>Simulated feed · Dubai airspace</span>
        <span>SkyTrust advises. A person decides.</span>
        <span>SkyTrust v0.1</span>
      </footer>
    </>
  );
}

export function LiveMap() {
  const state = useAsync(loadLive);
  return <Loaded state={state}>{(data) => <LiveView {...data} />}</Loaded>;
}
