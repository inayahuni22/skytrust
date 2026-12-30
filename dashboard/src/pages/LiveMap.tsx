// Live map. Two modes, picked by the data source:
//   static (the deployed demo): no live feed, so this loops the clean replay
//     (ten drones on their filed routes, no attack) at real-time speed.
//   api (local FastAPI): polls GET /api/live every 2 s and shows the server's
//     live source: simulated drones (optionally with an injected attack) or
//     real aircraft from adsb.lol.
// Every dot colour and label comes from the Python check engine's report;
// the page only picks which reports to show.

import { useMemo, type ReactNode } from "react";

import { dataSource } from "../data";
import type { Label, LiveFrame, MapLayers, Replay } from "../data/types";
import { useAsync } from "../useAsync";
import { ErrorState, InlineLegend, LabelBadge, Loaded, LoadingState, Notice } from "../components/ui";
import { AirspaceMap } from "../components/AirspaceMap";
import { mmss, utc } from "../format";
import { labelCounts } from "../labels";
import { buildTracks, snapshotAt, useLoopClock, type AircraftState } from "../playback";
import { useLiveFeed } from "../live";

const TRAIL_S = 60;

// ---------- shared layout ----------

function Header({ status }: { status: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
      <div>
        <div className="font-mono text-[10px] uppercase tracking-[0.18em] text-ink-500">
          Airspace operations / Live traffic
        </div>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-ink-100">Live map</h1>
        <p className="mt-0.5 text-sm text-ink-300">Dubai airspace · trust labels for every position report</p>
      </div>
      <div className="flex flex-wrap items-center gap-2 rounded-md border border-ink-700 bg-ink-900 px-3 py-2 font-mono text-xs text-ink-300">
        {status}
      </div>
    </div>
  );
}

function PlayGlyph() {
  return (
    <svg width="10" height="10" viewBox="0 0 10 10" className="text-trusted" aria-hidden>
      <path d="M1 0.5v9l8-4.5z" fill="currentColor" />
    </svg>
  );
}

function MapColumn({ map, note, count, labelTotals, attacked, children }: {
  map: MapLayers;
  note: ReactNode;
  count: string;
  labelTotals: Record<Label, number>; // reports per label, for the legend
  attacked?: boolean; // an attacked drone is marked on the map
  children: ReactNode;
}) {
  return (
    <section className="min-w-0">
      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-ink-100">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="text-ink-300" aria-hidden>
            <path d="M12 21s-7-6.2-7-12a7 7 0 0 1 14 0c0 5.8-7 12-7 12z" />
            <circle cx="12" cy="9" r="2.5" />
          </svg>
          Dubai airspace
        </h2>
        <InlineLegend counts={labelTotals} attacked={attacked} />
      </div>
      <div className="h-[clamp(360px,62vh,640px)] overflow-hidden rounded-lg border border-ink-700">{children}</div>
      <div className="mt-2 flex flex-wrap justify-between gap-2 text-[11px] text-ink-500">
        <span>
          {map.no_fly_zones.map((z) => z.name).join(" and ")} no-fly zones (red) · {map.receivers.length} receivers
          (grey rings) · {note}
        </span>
        <span className="font-mono">{count}</span>
      </div>
    </section>
  );
}

/** Tracked aircraft list, styled like the prototype's alert list. */
function TrackedList({ aircraft, t0, empty, showReason }: {
  aircraft: AircraftState[];
  t0: number;
  empty?: string;
  showReason?: boolean;
}) {
  return (
    <section>
      <div className="mb-2.5 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-ink-100">Tracked aircraft</h2>
        <span className="font-mono text-[11px] text-ink-500">{aircraft.length} in view</span>
      </div>
      <ul className="max-h-[clamp(360px,62vh,640px)] divide-y divide-ink-700 overflow-y-auto border-y border-ink-700 pr-1">
        {aircraft.length === 0 && empty && <li className="py-3 text-xs text-ink-500">{empty}</li>}
        {aircraft.map((a) => (
          <li key={a.key} className="py-3">
            <div className="flex items-center justify-between">
              <LabelBadge label={a.current.label} />
              <span className="font-mono text-[11px] text-ink-500">{utc(t0 + a.current.t)} UTC</span>
            </div>
            <div className="mt-1.5 font-mono text-xs font-semibold text-ink-100">{a.id}</div>
            <div className="mt-0.5 text-xs text-ink-300">
              {a.callsign}
              {a.current.alt !== null && <span className="text-ink-500"> · {Math.round(a.current.alt)} m</span>}
              <span className="text-ink-500">
                {" "}· {a.current.lat!.toFixed(4)}, {a.current.lon!.toFixed(4)}
              </span>
            </div>
            {/* Not Trusted: the combiner's own reason, as sent by the API. */}
            {showReason && a.current.combined && (
              <div className="mt-1 text-[11px] leading-snug text-ink-500">{a.current.combined}</div>
            )}
          </li>
        ))}
      </ul>
      <p className="mt-3 text-[11px] leading-relaxed text-ink-500">
        Labels come from the Python check engine; this page only displays them. Unknown means missing
        evidence, not an attack.
      </p>
    </section>
  );
}

function Footer({ feed }: { feed: string }) {
  return (
    <footer className="mt-6 flex flex-wrap justify-between gap-2 border-t border-ink-700 pt-3 font-mono text-[10px] uppercase tracking-wider text-ink-500">
      <span>{feed} · Dubai airspace</span>
      <span>SkyTrust advises. A person decides.</span>
      <span>SkyTrust v0.1</span>
    </footer>
  );
}

// ---------- static mode: loop the clean replay ----------

async function loadLoop(): Promise<{ map: MapLayers; clean: Replay }> {
  const [map, clean] = await Promise.all([dataSource.getMap(), dataSource.getReplay("clean")]);
  return { map, clean };
}

function ReplayLoopView({ map, clean }: { map: MapLayers; clean: Replay }) {
  const tracks = useMemo(() => buildTracks(clean), [clean]);
  const totals = useMemo(() => labelCounts(clean.reports), [clean]);
  const t = useLoopClock(clean.duration_s);
  const aircraft = snapshotAt(tracks, t, TRAIL_S);

  return (
    <>
      <Header
        status={
          <>
            <PlayGlyph />
            <span>Clean replay · loop</span>
            <span className="text-ink-500">|</span>
            <span className="text-ink-100">{mmss(t)}</span>
            <span className="text-ink-500">/ {mmss(clean.duration_s)}</span>
          </>
        }
      />
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
        <MapColumn
          map={map}
          note={<>dashed lines are filed routes · trails show the last {TRAIL_S} s · legend counts reports in this replay</>}
          labelTotals={totals}
          count={`${aircraft.length} tracked drones`}
        >
          <AirspaceMap layers={map} replay={clean} aircraft={aircraft} labels={map.labels} />
        </MapColumn>
        <TrackedList aircraft={aircraft} t0={clean.t0} empty="No drones in view at this point of the replay." />
      </div>
      <Footer feed="Simulated feed" />
    </>
  );
}

// ---------- api mode: the local API's live feed ----------

function LiveStatus({ frame }: { frame: Omit<LiveFrame, "reports"> }) {
  const s = frame.status;
  return (
    <>
      <span className="relative flex h-2 w-2" aria-hidden>
        <span className={`absolute inline-flex h-full w-full rounded-full bg-trusted opacity-60 ${frame.ended ? "" : "animate-ping"}`} />
        <span className="relative inline-flex h-2 w-2 rounded-full bg-trusted" />
      </span>
      <span>{frame.label}</span>
      <span className="text-ink-500">|</span>
      {frame.source === "sim" ? (
        <>
          <span className="text-ink-100">{utc(frame.t0 + frame.now)} UTC</span>
          {frame.ended && <span className="text-ink-500">· run ended, restart the API</span>}
        </>
      ) : (
        <span className="text-ink-100">
          {s?.last_poll == null
            ? "waiting for the first poll"
            : `polled ${utc(frame.t0 + s.last_poll)} UTC · next in ${s.next_poll_in_s ?? "?"} s · ${s.requests_today}/${s.daily_cap} today`}
        </span>
      )}
    </>
  );
}

function AttackBanner({ attack, now }: { attack: NonNullable<LiveFrame["attack"]>; now: number }) {
  const phase =
    now < attack.start
      ? `starts in ${Math.ceil(attack.start - now)} s`
      : now <= attack.end
        ? `running, ${Math.floor(now - attack.start)} s of ${attack.end - attack.start} s`
        : "over";
  const twoTransmitters = ["clone", "replay", "replay_sametime"].includes(attack.type);
  return (
    <div className="mb-4 rounded-md border border-accent/40 bg-accent/5 px-3 py-2 text-xs text-ink-300">
      <span className="font-mono uppercase tracking-wider text-accent">Injected attack</span>{" "}
      <span className="text-ink-100">{attack.type}</span> on <span className="font-mono text-ink-100">{attack.victim}</span>{" "}
      (white dashed square) · {phase}. Set with SKYTRUST_ATTACK; parameters drawn from the injector's ranges, so it can
      be missed.
      {twoTransmitters && (
        <> Two transmitters share one ID and live data has no ground truth, so the map draws them as one track.</>
      )}
    </div>
  );
}

function LiveFeedView({ map, getLive }: { map: MapLayers; getLive: (since: number | null) => Promise<LiveFrame> }) {
  const { frame, reports, error } = useLiveFeed(getLive);
  const isAdsb = frame?.source === "adsb";
  const trailS = isAdsb ? (frame?.history_s ?? 900) : TRAIL_S;

  const buffer = useMemo(
    () => ({ attack: null, aircraft: frame?.aircraft ?? [], reports, routes: frame?.routes ?? {} }),
    [frame, reports],
  );
  const tracks = useMemo(() => buildTracks(buffer), [buffer]);
  const totals = useMemo(() => labelCounts(reports), [reports]);
  // The server says who is still being heard (`active`); the page only filters by it.
  const aircraft = frame
    ? snapshotAt(tracks, frame.now, trailS, Infinity).filter((a) => frame.active.includes(a.id))
    : [];

  if (!frame) {
    // No Retry button: the feed keeps polling on its own and recovers by itself.
    return error ? (
      <ErrorState
        what="the live feed"
        message={error}
        hint="Check that the local API is running (python -m uvicorn skytrust.api.app:app). The page keeps trying every 2 s."
      />
    ) : (
      <LoadingState what="the live feed" tall />
    );
  }

  const adsbError = frame.status?.error;
  return (
    <>
      <Header status={<LiveStatus frame={frame} />} />
      {error && (
        <Notice>
          <span className="text-ink-100">Connection lost, retrying.</span> Showing the last data received.{" "}
          <span className="font-mono text-ink-500">{error}</span>
        </Notice>
      )}
      {adsbError && (
        <div className="mb-4 rounded-md border border-ink-700 bg-ink-850 px-3 py-2 font-mono text-xs text-ink-300">
          adsb.lol: {adsbError}
        </div>
      )}
      {frame.attack && <AttackBanner attack={frame.attack} now={frame.now} />}
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
        <MapColumn
          map={map}
          note={
            isAdsb ? (
              <>polled every {frame.status?.poll_interval_s ?? 180} s · trails show the last {Math.round(trailS / 60)} min · legend counts reports in that time</>
            ) : (
              <>
                dashed lines are filed routes · trails show the last {TRAIL_S} s · legend counts reports in the last{" "}
                {Math.round(frame.history_s / 60)} min
              </>
            )
          }
          labelTotals={totals}
          attacked={!!frame.attack}
          count={`${aircraft.length} tracked ${isAdsb ? "aircraft" : "drones"}`}
        >
          <AirspaceMap
            layers={map}
            replay={buffer}
            aircraft={aircraft}
            labels={map.labels}
            highlightId={frame.attack?.victim}
            fit={isAdsb ? "bbox" : "traffic"}
          />
        </MapColumn>
        <TrackedList
          aircraft={aircraft}
          t0={frame.t0}
          showReason
          empty={
            isAdsb
              ? frame.status?.last_poll == null
                ? "Waiting for the first adsb.lol poll…"
                : "No aircraft in the Dubai box right now (free ADS-B coverage here is thin)."
              : "No drones in view."
          }
        />
      </div>
      {isAdsb && (
        <p className="mt-3 text-[11px] leading-relaxed text-ink-500">
          Real aircraft have no per-receiver signal strength, filed route or network fix in this feed, so those checks
          say Unknown and a believable aircraft is "Trusted (consistent, not independently verified)".
        </p>
      )}
      <Footer feed={isAdsb ? "Live ADS-B (adsb.lol, ODbL)" : "Simulated feed"} />
    </>
  );
}

function LiveFeedPage({ getLive }: { getLive: (since: number | null) => Promise<LiveFrame> }) {
  const map = useAsync(() => dataSource.getMap());
  return (
    <Loaded state={map} what="the airspace map" tall>
      {(m) => <LiveFeedView map={m} getLive={getLive} />}
    </Loaded>
  );
}

function ReplayLoopPage() {
  const state = useAsync(loadLoop);
  return (
    <Loaded state={state} what="the map and the clean replay" tall>
      {(data) => <ReplayLoopView {...data} />}
    </Loaded>
  );
}

// The source is fixed at build time, so this choice never changes while the page is open.
export function LiveMap() {
  return dataSource.getLive ? <LiveFeedPage getLive={dataSource.getLive} /> : <ReplayLoopPage />;
}
