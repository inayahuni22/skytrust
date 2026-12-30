// Attack lab: pick a recorded scenario (from replays/index.json) and play it
// on the map. Play/pause, 1x/4x/16x, and a scrubber with markers for attack
// start, attack end and the first catch. Missed scenarios say "not caught"
// with the reason recorded in the evaluation.
//
// The page only chooses which moment to show. Every label, reason, marker time
// and outcome is copied from the JSON the Python export wrote; nothing here
// decides whether an attack was caught.
//
// "Ground truth" toggle: in clone and replay attacks two transmitters send under
// one ID. With the toggle on, the evaluation's truth tags split them into two
// dots (display only). Off shows what SkyTrust itself receives: one ID.

import { useEffect, useMemo, useState, type ReactNode } from "react";

import { dataSource } from "../data";
import type { CheckName, MapLayers, Outcome, Replay, ReplayIndexEntry, Report } from "../data/types";
import { useAsync } from "../useAsync";
import { EmptyState, InlineLegend, LabelBadge, Loaded, Notice } from "../components/ui";
import { AirspaceMap } from "../components/AirspaceMap";
import { Scrubber, type Lane, type Marker } from "../components/Scrubber";
import { mmss, utc } from "../format";
import { LABEL_HEX, labelCounts } from "../labels";
import { subFromHash } from "../pages";
import { reasonRow } from "../reasonRows";
import {
  SPEEDS,
  buildTracks,
  hasSecondTransmitter,
  labelRuns,
  reportAt,
  snapshotAt,
  usePlayer,
  useThrottled,
  type Track,
} from "../playback";
import { MISSED_HEX } from "../truth";

const TRAIL_S = 60;

// Marker colours (hex, because they are also used as inline styles).
const RED = "#f43f5e"; // attack window: same red as Suspicious
const CYAN = "#22d3ee"; // caught: the accent colour
// Not caught: MISSED_HEX (slate), never amber, which only means Unknown.

const OUTCOME_STYLE: Record<Outcome, string> = {
  clean: "border-trusted/40 text-trusted",
  caught: "border-accent/40 text-accent",
  missed: "border-missed/60 text-missed",
};
const OUTCOME_TEXT: Record<Outcome, string> = { clean: "clean", caught: "caught", missed: "not caught" };

function OutcomeTag({ outcome }: { outcome: Outcome }) {
  return (
    <span className={`shrink-0 rounded border px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider ${OUTCOME_STYLE[outcome]}`}>
      {OUTCOME_TEXT[outcome]}
    </span>
  );
}

async function loadLab(): Promise<{ map: MapLayers; index: ReplayIndexEntry[] }> {
  const [map, index] = await Promise.all([dataSource.getMap(), dataSource.listReplays()]);
  return { map, index };
}

/**
 * The selected scenario lives in the URL (#/lab/<id>) so a link opens it.
 * Default: the first scenario with an attack.
 */
function useScenario(index: ReplayIndexEntry[]): [string, (id: string) => void, string] {
  // [selected id, id the URL asked for but doesn't exist ("" if none)]
  const read = (): [string, string] => {
    const wanted = subFromHash(window.location.hash);
    if (index.some((r) => r.id === wanted)) return [wanted, ""];
    return [(index.find((r) => r.outcome !== "clean") ?? index[0]).id, wanted];
  };
  const [[id, missing], setSel] = useState(read);
  useEffect(() => {
    const onHash = () => setSel(read());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, [index]); // read() only depends on index
  const select = (next: string) => {
    window.location.hash = `#/lab/${encodeURIComponent(next)}`;
  };
  return [id, select, missing];
}

// ---------- scenario picker ----------

function Picker({ index, selected, onSelect }: {
  index: ReplayIndexEntry[];
  selected: string;
  onSelect: (id: string) => void;
}) {
  return (
    <section>
      <div className="mb-2.5 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-ink-100">Scenarios</h2>
        <span className="font-mono text-[11px] text-ink-500">{index.length} replays</span>
      </div>
      <ul className="space-y-1.5">
        {index.map((r) => {
          const active = r.id === selected;
          return (
            <li key={r.id}>
              <button
                type="button"
                onClick={() => onSelect(r.id)}
                aria-pressed={active}
                className={`w-full rounded-md border px-3 py-2 text-left transition-colors ${
                  active ? "border-accent/60 bg-accent/10" : "border-ink-700 bg-ink-900/90 hover:bg-ink-850"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <span className={`text-xs font-medium ${active ? "text-ink-100" : "text-ink-300"}`}>{r.title}</span>
                  <OutcomeTag outcome={r.outcome} />
                </div>
                <div className="mt-1 flex flex-wrap gap-x-3 font-mono text-[10px] text-ink-500">
                  <span>{r.attack_id ?? "no attack"}</span>
                  {r.delay_s !== null && <span>caught after {r.delay_s} s</span>}
                  {r.posthoc && <span className="text-ink-300">post-hoc rule</span>}
                </div>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

// ---------- outcome callout ----------

function OutcomeCallout({ replay, entry, onSeek }: {
  replay: Replay;
  entry: ReplayIndexEntry;
  onSeek: (t: number) => void;
}) {
  const o = replay.outcome ?? {};
  const afterFlag = replay.events.find((e) => e.kind === "first_after_attack_flag");

  if (entry.outcome === "clean") {
    return (
      <Callout tone="border-trusted/40 bg-trusted/5" title={<span className="text-trusted">No attack</span>}>
        {o.suspicious_reports === 0
          ? "No report in this replay was labelled Suspicious."
          : `${o.suspicious_reports} reports were labelled Suspicious.`}
      </Callout>
    );
  }

  if (entry.outcome === "missed") {
    return (
      <Callout
        tone="border-missed/50 bg-missed/10"
        title={<span className="text-missed">Not caught</span>}
      >
        <p>No injected message was labelled Suspicious while the attack ran (strict count).</p>
        {o.why && (
          <p className="mt-1">
            <span className="text-ink-500">Why: </span>
            <span className="text-ink-100">{o.why}</span>
          </p>
        )}
        {afterFlag && (o.after_attack_flags ?? 0) > 0 && (
          <p className="mt-1 text-ink-500">
            The {o.after_attack_flags} Suspicious reports from{" "}
            <SeekLink t={afterFlag.t} onSeek={onSeek} /> are the drone jumping back to its true position after the
            attack ended. They don't count as a catch.
          </p>
        )}
      </Callout>
    );
  }

  return (
    <Callout
      tone="border-accent/40 bg-accent/5"
      title={<span className="text-accent">Caught after {o.delay_s} s</span>}
    >
      {o.checks && o.checks.length > 0 && (
        <p>
          <span className="text-ink-500">Checks that flagged the attack: </span>
          <span className="font-mono text-ink-100">{o.checks.join(", ")}</span>
        </p>
      )}
      {entry.posthoc && (
        <p className="mt-1 text-ink-100">
          Caught by the same-timestamp rule, added after the frozen evaluation (post-hoc). Reported separately from
          the headline results.
        </p>
      )}
    </Callout>
  );
}

function Callout({ tone, title, children }: { tone: string; title: ReactNode; children: ReactNode }) {
  return (
    <div className={`rounded-md border px-4 py-3 text-xs leading-relaxed text-ink-300 ${tone}`}>
      <div className="mb-1 font-mono text-sm font-semibold uppercase tracking-wider">{title}</div>
      {children}
    </div>
  );
}

function SeekLink({ t, onSeek }: { t: number; onSeek: (t: number) => void }) {
  return (
    <button type="button" onClick={() => onSeek(t)} className="font-mono text-accent hover:underline">
      {mmss(t)}
    </button>
  );
}

// ---------- the victim right now ----------

// Built to stay still during playback: every check that is ever flagged in this
// scenario keeps its own row (dimmed while it isn't flagged), numbers sit in
// fixed-width columns, the full-reason box has a fixed height, and the page
// passes a `t` that moves at most once per second while playing.

const VERDICT_TEXT: Record<string, string> = { O: "OK", U: "Unknown", S: "Suspicious" };
const VERDICT_HEX: Record<string, string> = {
  O: LABEL_HEX.trusted,
  U: LABEL_HEX.unknown,
  S: LABEL_HEX.suspicious,
};

function CheckRow({ check, verdict, reason }: { check: CheckName; verdict: string | null; reason?: string }) {
  const row = verdict ? reasonRow(check, verdict, reason) : { phrase: "no report yet", value: "", note: "" };
  const flagged = verdict === "S";
  return (
    <li className="grid h-9 grid-cols-[0.5rem_minmax(0,1fr)_9ch_13ch] items-center gap-x-2 font-mono text-[11px] leading-4 tabular-nums">
      <span
        className="h-2 w-2 rounded-full"
        style={{ background: verdict ? VERDICT_HEX[verdict] : "var(--color-ink-700)" }}
        role="img"
        aria-label={verdict ? VERDICT_TEXT[verdict] : "no report"}
      />
      <span className={flagged ? "font-semibold text-ink-100" : "text-ink-300"}>{check}</span>
      <span className="whitespace-nowrap text-right text-ink-100">{row.value}</span>
      <span className="whitespace-nowrap text-right text-ink-300">{row.note}</span>
      <span className={`col-span-3 col-start-2 truncate font-sans ${flagged ? "text-ink-300" : "text-ink-500"}`}>
        {row.phrase}
      </span>
    </li>
  );
}

function TrackNow({ track, checks, t, playing, groundTruth }: {
  track: Track;
  checks: CheckName[];
  t: number;
  playing: boolean;
  groundTruth: boolean;
}) {
  const r = reportAt(track, t);
  // The report being read: held while the pointer (or focus) is on this block.
  const [held, setHeld] = useState<Report | null>(null);
  const full = playing ? held : r;
  // One row per check that flags this track at any point, in the engine's order.
  const rows = useMemo(
    () => checks.map((name, i) => ({ name, i })).filter(({ i }) => track.reports.some((x) => x.v[i] === "S")),
    [checks, track],
  );

  return (
    <li
      className="py-3 outline-none focus-visible:ring-2 focus-visible:ring-accent/60"
      tabIndex={0}
      onMouseEnter={() => setHeld(r)}
      onMouseLeave={() => setHeld(null)}
      onFocus={() => setHeld(r)}
      onBlur={() => setHeld(null)}
    >
      <div className="flex h-6 items-center justify-between gap-2">
        {r ? <LabelBadge label={r.label} /> : <span className="text-xs text-ink-500">no report yet</span>}
        <span className="truncate font-mono text-[11px] text-ink-500">
          {track.transmitter === "attacker" ? "attacker transmitter (ground truth)" : track.callsign}
        </span>
      </div>
      <div className="mt-1.5 h-4 truncate font-mono text-xs font-semibold text-ink-100">
        {track.id}
        {groundTruth && r?.truth && (
          <span className="ml-2 font-normal text-ink-500">truth: {r.truth.replace("_", " ")}</span>
        )}
      </div>
      {rows.length > 0 && (
        <ul className="mt-2 space-y-1">
          {rows.map(({ name, i }) => (
            <CheckRow key={name} check={name} verdict={r ? r.v[i] : null} reason={r?.reasons?.[name]} />
          ))}
        </ul>
      )}
      {/* The Python reason, word for word. Fixed height, so it never moves what's below. */}
      <div className="mt-2 h-36 overflow-y-auto rounded border border-ink-700 bg-ink-950/60 px-2 py-1.5 text-[11px] leading-4">
        {full ? (
          <>
            <div className="font-mono text-ink-500">Full reason, report at {mmss(full.t)}</div>
            <p className="mt-0.5 break-words text-ink-300">{full.combined ?? "No reason text for this report."}</p>
          </>
        ) : (
          <span className="text-ink-500">{r || playing ? "Pause or hover here for the full reason." : "No report yet."}</span>
        )}
      </div>
    </li>
  );
}

function VictimNow({ replay, victimTracks, t, playing, groundTruth }: {
  replay: Replay;
  victimTracks: Track[];
  t: number;
  playing: boolean;
  groundTruth: boolean;
}) {
  const a = replay.attack!;
  const phase = t < a.start ? `attack starts at ${mmss(a.start)}` : t <= a.end ? "attack running" : "attack over";
  return (
    <section>
      <div className="mb-2.5 flex items-center justify-between whitespace-nowrap">
        <h2 className="text-sm font-semibold tabular-nums text-ink-100">Attacked drone at {mmss(t)}</h2>
        <span className="font-mono text-[11px] text-ink-500">{phase}</span>
      </div>
      <ul className="divide-y divide-ink-700 border-y border-ink-700">
        {victimTracks.map((track) => (
          <TrackNow
            key={track.key}
            track={track}
            checks={replay.checks}
            t={t}
            playing={playing}
            groundTruth={groundTruth}
          />
        ))}
      </ul>
      <p className="mt-1.5 text-[11px] text-ink-500">
        One row per check that flags this ID at some point in the scenario. Updates once per second while playing.
      </p>
    </section>
  );
}

// ---------- player ----------

function PlayIcon({ playing }: { playing: boolean }) {
  return playing ? (
    <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden>
      <rect x="2" y="1.5" width="3" height="9" fill="currentColor" />
      <rect x="7" y="1.5" width="3" height="9" fill="currentColor" />
    </svg>
  ) : (
    <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden>
      <path d="M2.5 1v10l8.5-5z" fill="currentColor" />
    </svg>
  );
}

/** On/off switch for the ground-truth split (on by default). */
function TruthToggle({ on, onChange }: { on: boolean; onChange: (on: boolean) => void }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      onClick={() => onChange(!on)}
      className="flex items-center gap-2 rounded-md border border-ink-700 px-2 py-1 text-[11px] text-ink-300 hover:bg-ink-850"
      title="Use the evaluation's ground truth to split the real drone from the attacker's transmitter"
    >
      <span className={`relative h-3.5 w-6 rounded-full transition-colors ${on ? "bg-accent/70" : "bg-ink-700"}`}>
        <span
          className={`absolute top-0.5 h-2.5 w-2.5 rounded-full bg-ink-100 transition-all ${on ? "left-3" : "left-0.5"}`}
        />
      </span>
      Ground truth
      <span className="font-mono text-[10px] uppercase text-ink-500">{on ? "on" : "off"}</span>
    </button>
  );
}

function ReplayView({ map, replay, entry, side, groundTruth, setGroundTruth }: {
  map: MapLayers;
  replay: Replay;
  entry: ReplayIndexEntry;
  side: ReactNode;
  groundTruth: boolean;
  setGroundTruth: (on: boolean) => void;
}) {
  const twoTransmitters = useMemo(() => hasSecondTransmitter(replay), [replay]);
  const tracks = useMemo(() => buildTracks(replay, groundTruth), [replay, groundTruth]);
  const player = usePlayer(replay.duration_s);
  const panelT = useThrottled(player.t, player.playing); // the text panel's slower clock
  const totals = useMemo(() => labelCounts(replay.reports), [replay]);
  const aircraft = snapshotAt(tracks, player.t, TRAIL_S);

  const attack = replay.attack;
  const victimTracks = useMemo(
    () => (attack ? tracks.filter((tr) => tr.id === attack.victim) : []),
    [tracks, attack],
  );

  // Scrubber markers, straight from the replay's event list.
  const markers = useMemo(() => {
    const out: Marker[] = [];
    for (const e of replay.events) {
      if (e.kind === "attack_start") out.push({ t: e.t, text: `attack start ${mmss(e.t)}`, colour: RED, row: "above" });
      if (e.kind === "attack_end") out.push({ t: e.t, text: `attack end ${mmss(e.t)}`, colour: RED, row: "above" });
      if (e.kind === "first_caught") out.push({ t: e.t, text: `first caught ${mmss(e.t)}`, colour: CYAN, row: "below" });
    }
    if (entry.outcome === "missed" && attack) {
      out.push({ t: attack.end, text: "not caught", colour: MISSED_HEX, row: "below", pill: true });
    }
    return out;
  }, [replay, entry, attack]);

  const lanes: Lane[] = useMemo(
    () =>
      victimTracks.map((tr) => ({
        key: tr.key,
        name: tr.transmitter === "attacker" ? `${tr.id} attacker` : `${tr.id} ${tr.callsign}`,
        runs: labelRuns(tr.reports),
      })),
    [victimTracks],
  );

  return (
    <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
      <section className="min-w-0 space-y-3">
        {/* Scenario header */}
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-base font-semibold text-ink-100">{entry.title}</h2>
            <OutcomeTag outcome={entry.outcome} />
            {entry.posthoc && (
              <span className="rounded border border-dashed border-ink-300/60 px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-ink-300">
                post-hoc
              </span>
            )}
          </div>
          <p className="mt-1 text-sm text-ink-300">{replay.summary}</p>
          <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11px] text-ink-500">
            {attack && (
              <>
                <span>{attack.attack_id}</span>
                <span>victim {attack.victim}</span>
                <span>{attack.variant}</span>
              </>
            )}
            <span>seed {replay.source.seed}</span>
            <span>{replay.source.rules}</span>
          </div>
        </div>

        <OutcomeCallout replay={replay} entry={entry} onSeek={player.seek} />

        {/* Map */}
        <div>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            {twoTransmitters ? <TruthToggle on={groundTruth} onChange={setGroundTruth} /> : <span />}
            <InlineLegend counts={totals} attacked={!!attack} />
          </div>
          <div className="h-[clamp(320px,52vh,560px)] overflow-hidden rounded-lg border border-ink-700">
            <AirspaceMap key={replay.id} layers={map} replay={replay} aircraft={aircraft} labels={map.labels} highlightId={attack?.victim} />
          </div>
          <p className="mt-1.5 text-[11px] text-ink-500">
            {attack && "White dashed square: the attacked drone. "}
            Trails show the last {TRAIL_S} s. Legend numbers count position reports in this scenario, all aircraft.
          </p>
          {twoTransmitters && attack && (
            <p className="mt-1 flex items-start gap-2 text-[11px] text-ink-300">
              <span
                aria-hidden
                className={`mt-0.5 inline-block h-2.5 w-2.5 shrink-0 rounded-full border-2 ${
                  groundTruth ? "border-dashed border-ink-300 bg-ink-300/30" : "border-ink-950 bg-ink-300"
                }`}
              />
              {groundTruth ? (
                <span>
                  Hollow dashed dot: the attacker's transmitter, separated from the real drone using the evaluation's
                  ground truth. SkyTrust itself only sees one ID ({attack.victim}) reporting from two places.
                </span>
              ) : (
                <span>
                  Ground truth off: every report under {attack.victim} is one dot, as SkyTrust receives them. The dot
                  jumps between the real drone and the attacker.
                </span>
              )}
            </p>
          )}
        </div>

        {/* Player */}
        <div className="rounded-lg border border-ink-700 bg-ink-900/90 p-3">
          <div className="mb-1 flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={player.toggle}
              className="flex h-8 w-8 items-center justify-center rounded-md border border-accent/50 bg-accent/10 text-accent hover:bg-accent/20"
              aria-label={player.playing ? "Pause" : "Play"}
            >
              <PlayIcon playing={player.playing} />
            </button>
            <div className="flex overflow-hidden rounded-md border border-ink-700" role="group" aria-label="Playback speed">
              {SPEEDS.map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => player.setSpeed(s)}
                  aria-pressed={player.speed === s}
                  className={`px-2.5 py-1 font-mono text-xs ${
                    player.speed === s ? "bg-accent/15 text-accent" : "text-ink-300 hover:bg-ink-850"
                  }`}
                >
                  {s}×
                </button>
              ))}
            </div>
            <div className="font-mono text-xs">
              <span className="text-ink-100">{mmss(player.t)}</span>
              <span className="text-ink-500"> / {mmss(replay.duration_s)}</span>
              <span className="ml-3 text-ink-500">{utc(replay.t0 + player.t)} UTC</span>
            </div>
            <div className="ml-auto flex flex-wrap gap-1.5">
              {markers
                .filter((m) => !m.pill)
                .map((m) => (
                  <button
                    key={m.text}
                    type="button"
                    onClick={() => player.seek(m.t)}
                    className="rounded border border-ink-700 px-2 py-0.5 font-mono text-[10px] text-ink-300 hover:bg-ink-850"
                    title={`Jump to ${m.text}`}
                  >
                    <span style={{ color: m.colour }}>●</span> {m.text.replace(/ \d\d:\d\d$/, "")}
                  </button>
                ))}
            </div>
          </div>
          <Scrubber
            durationS={replay.duration_s}
            t={player.t}
            onSeek={player.seek}
            markers={markers}
            attackWindow={attack ? [attack.start, attack.end] : undefined}
            lanes={lanes}
          />
        </div>
      </section>

      <aside className="space-y-6">
        {attack && <VictimNow replay={replay} victimTracks={victimTracks} t={panelT} playing={player.playing} groundTruth={groundTruth} />}
        {side}
      </aside>
    </div>
  );
}

function Lab({ map, index }: { map: MapLayers; index: ReplayIndexEntry[] }) {
  const [selected, select, missing] = useScenario(index);
  const entry = index.find((r) => r.id === selected)!;
  const replay = useAsync(() => dataSource.getReplay(selected), [selected]);
  const picker = <Picker index={index} selected={selected} onSelect={select} />;
  // Kept here (not in ReplayView) so the choice survives switching scenarios.
  const [groundTruth, setGroundTruth] = useState(true);

  return (
    <>
      <div className="mb-5">
        <div className="font-mono text-[10px] uppercase tracking-[0.18em] text-ink-500">Airspace operations / Attack lab</div>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-ink-100">Attack lab</h1>
        <p className="mt-0.5 text-sm text-ink-300">
          Recorded runs with one injected attack each. Thresholds were frozen before any attack ran.
        </p>
      </div>
      {missing && (
        <Notice>
          This link asks for a scenario called <span className="font-mono text-ink-100">{missing}</span>, which isn't
          in the exported replays. Showing <span className="font-mono text-ink-100">{entry.id}</span> instead; pick
          another from the list.
        </Notice>
      )}
      {replay.status === "ready" && replay.data.id === selected ? (
        // key: a new scenario starts a fresh player at 0 s
        <ReplayView
          key={selected}
          map={map}
          replay={replay.data}
          entry={entry}
          side={picker}
          groundTruth={groundTruth}
          setGroundTruth={setGroundTruth}
        />
      ) : (
        <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
          <div>
            <Loaded state={replay} what={`the ${entry.id} replay`} tall>{() => null}</Loaded>
          </div>
          <aside>{picker}</aside>
        </div>
      )}
    </>
  );
}

export function AttackLab() {
  const state = useAsync(loadLab);
  return (
    <Loaded state={state} what="the attack scenarios" tall>
      {({ map, index }) =>
        index.length === 0 ? (
          <EmptyState title="No attack scenarios yet">
            The replay index is empty. Run <span className="font-mono">python scripts/export_dashboard.py replays</span>{" "}
            to export them.
          </EmptyState>
        ) : (
          <Lab map={map} index={index} />
        )
      }
    </Loaded>
  );
}
