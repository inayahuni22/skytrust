// Alerts: every display-only alert episode from the exported replays.
// An episode is a stretch of Suspicious reports on one ID, ended by a gap of
// more than 10 s (serialize.alert_episodes). Severity, checks and the episode's
// ground-truth tag all come from the JSON; this page only lists and draws them.
//
// Clicking an episode opens:
//   - the 8-check verdict table for one report (the first one by default,
//     or whichever report is picked on the timeline), with each check's reason;
//   - the episode timeline: checks x time, one column per report under that ID,
//     with a ground-truth band that colours the attack, the real aircraft and
//     the real track after the attack differently (truth tags, display only).
// The selected episode lives in the URL (#/alerts/<replay>:<n>).

import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

import { dataSource } from "../data";
import type { CheckName, Episode, Replay, ReplayIndexEntry, Report, ReportTruth } from "../data/types";
import { useAsync } from "../useAsync";
import { EmptyState, LabelBadge, Loaded, PageHeader, PostHocBadge } from "../components/ui";
import { LABEL_HEX, LABEL_TEXT } from "../labels";
import { EPISODE_TRUTH_HEX, EPISODE_TRUTH_TEXT, TRUTH_HEX, TRUTH_TEXT } from "../truth";
import { mmss, utc } from "../format";
import { subFromHash } from "../pages";

/** Context shown either side of the episode on the timeline (the episode gap). */
const PAD_S = 10;

interface AlertItem {
  key: string; // "<replay id>:<n>", n counted from 1 within the replay
  n: number;
  entry: ReplayIndexEntry;
  replay: Replay;
  episode: Episode;
}

async function loadAlerts(): Promise<AlertItem[]> {
  const index = await dataSource.listReplays();
  const replays = await Promise.all(index.map((e) => dataSource.getReplay(e.id)));
  const items: AlertItem[] = [];
  index.forEach((entry, i) => {
    replays[i].episodes.forEach((episode, j) => {
      items.push({ key: `${entry.id}:${j + 1}`, n: j + 1, entry, replay: replays[i], episode });
    });
  });
  return items;
}

/**
 * Selected episode from the URL; "" if none or unknown. The third value is a
 * key the URL asked for that doesn't exist ("" if none), so the page can say so.
 */
function useSelected(items: AlertItem[]): [string, (key: string) => void, string] {
  const read = (): [string, string] => {
    const wanted = subFromHash(window.location.hash);
    return items.some((a) => a.key === wanted) ? [wanted, ""] : ["", wanted];
  };
  const [[key, missing], setKey] = useState(read);
  useEffect(() => {
    const onHash = () => setKey(read());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, [items]); // read() only depends on items
  const select = (next: string) => {
    window.location.hash = `#/alerts/${encodeURIComponent(next)}`;
  };
  return [key, select, missing];
}

// ---------- small badges ----------

/**
 * Severity is strength of evidence, not a label, so it is neutral: HIGH is solid
 * white, MEDIUM a grey outline. Red is left to the Suspicious label itself.
 */
function SeverityBadge({ severity }: { severity: Episode["severity"] }) {
  const cls =
    severity === "high"
      ? "border-ink-100 bg-ink-100 text-ink-950"
      : "border-ink-300/60 bg-transparent text-ink-300";
  return (
    <span className={`inline-block w-16 shrink-0 rounded border py-0.5 text-center font-mono text-[10px] font-semibold tracking-wider ${cls}`}>
      {severity === "high" ? "HIGH" : "MEDIUM"}
    </span>
  );
}

function TruthTag({ truth }: { truth?: Episode["truth"] }) {
  if (!truth) return null;
  const c = EPISODE_TRUTH_HEX[truth];
  return (
    <span
      className="shrink-0 rounded border px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider"
      style={{ color: c, borderColor: `${c}66` }}
      title="Ground truth from the evaluation (SkyTrust doesn't see this)"
    >
      {EPISODE_TRUTH_TEXT[truth]}
    </span>
  );
}

// One-letter check verdicts (Report.v) as display text and colour.
const VERDICT: Record<string, { text: string; hex: string }> = {
  O: { text: "OK", hex: LABEL_HEX.trusted },
  U: { text: "Unknown", hex: LABEL_HEX.unknown },
  S: { text: "Suspicious", hex: LABEL_HEX.suspicious },
};

/** What the two severities mean (the rule itself is serialize.severity in Python). */
function SeverityNote() {
  return (
    <div className="mb-3 space-y-1.5 rounded-md border border-ink-700 bg-ink-900/90 px-3 py-2 text-[11px] leading-relaxed text-ink-300">
      <p>
        <span className="font-semibold text-ink-100">Severity is strength of evidence.</span> Both levels are{" "}
        <span className="text-suspicious">{LABEL_TEXT.suspicious}</span>.
      </p>
      <div className="flex items-start gap-2">
        <SeverityBadge severity="high" />
        <span>an independent source (signal strength or network) flagged it, or two or more checks agree</span>
      </div>
      <div className="flex items-start gap-2">
        <SeverityBadge severity="medium" />
        <span>one self-consistency check alone</span>
      </div>
    </div>
  );
}

// ---------- episode list ----------

type Filter = "all" | "high" | "medium";

function EpisodeList({ items, selected, onSelect }: {
  items: AlertItem[];
  selected: string;
  onSelect: (key: string) => void;
}) {
  const [filter, setFilter] = useState<Filter>("all");
  const count = (f: Filter) => items.filter((a) => f === "all" || a.episode.severity === f).length;
  const shown = items.filter((a) => filter === "all" || a.episode.severity === filter);

  return (
    <section>
      <div className="mb-2.5 flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-ink-100">Episodes</h2>
        <div className="flex overflow-hidden rounded-md border border-ink-700" role="group" aria-label="Filter by severity">
          {(["all", "high", "medium"] as const).map((f) => (
            <button
              key={f}
              type="button"
              onClick={() => setFilter(f)}
              aria-pressed={filter === f}
              className={`px-2 py-0.5 font-mono text-[10px] uppercase ${
                filter === f ? "bg-accent/15 text-accent" : "text-ink-300 hover:bg-ink-850"
              }`}
            >
              {f} {count(f)}
            </button>
          ))}
        </div>
      </div>
      <SeverityNote />
      <ul className="space-y-1.5">
        {shown.map((a) => {
          const e = a.episode;
          const active = a.key === selected;
          return (
            <li key={a.key}>
              <button
                type="button"
                onClick={() => onSelect(a.key)}
                aria-pressed={active}
                className={`w-full rounded-md border px-3 py-2 text-left transition-colors ${
                  active ? "border-accent/60 bg-accent/10" : "border-ink-700 bg-ink-900/90 hover:bg-ink-850"
                }`}
              >
                <div className="flex items-center gap-2">
                  <SeverityBadge severity={e.severity} />
                  <span className="font-mono text-xs font-semibold text-ink-100">{e.id}</span>
                  <span className="ml-auto">
                    <TruthTag truth={e.truth} />
                  </span>
                </div>
                <div className="mt-1.5 flex items-center gap-2">
                  <LabelBadge label="suspicious" />
                  <span className="truncate text-xs text-ink-300">{a.entry.title}</span>
                </div>
                <div className="mt-1 flex flex-wrap gap-x-3 font-mono text-[10px] text-ink-500">
                  <span>
                    {mmss(e.start)}–{mmss(e.end)}
                  </span>
                  <span>{Math.round(e.end - e.start)} s</span>
                  <span>{e.reports} reports</span>
                  <span className="text-ink-300">{e.checks.join(", ")}</span>
                </div>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

// ---------- episode timeline (checks x time) ----------

interface Row {
  name: string;
  colour: (r: Report) => string | null; // null: leave the cell empty
}

function EpisodeTimeline({ replay, episode, reports, checks, picked, onPick }: {
  replay: Replay;
  episode: Episode;
  reports: Report[]; // this ID's reports in the window, time order
  checks: CheckName[];
  picked: number; // index into reports
  onPick: (i: number) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const t0 = episode.start - PAD_S;
  const t1 = episode.end + PAD_S;
  const span = t1 - t0;
  const pct = (t: number) => `${((Math.max(t0, Math.min(t, t1)) - t0) / span) * 100}%`;

  // Rows: ground truth, the combiner's label, then one row per check.
  const rows: Row[] = [
    { name: "Ground truth", colour: (r) => (r.truth ? TRUTH_HEX[r.truth] : null) },
    { name: "Label", colour: (r) => LABEL_HEX[r.label] },
    ...checks.map((c, i) => ({ name: c, colour: (r: Report) => VERDICT[r.v[i]]?.hex ?? null })),
  ];

  // Each report colours the time until the next report, at most 2 s.
  const widths = reports.map((r, i) => Math.min((reports[i + 1]?.t ?? r.t + 2) - r.t, 2));

  // Nearest report to the pointer.
  const pickAt = (clientX: number) => {
    const box = ref.current!.getBoundingClientRect();
    const t = t0 + ((clientX - box.left) / box.width) * span;
    let best = 0;
    reports.forEach((r, i) => {
      if (Math.abs(r.t - t) < Math.abs(reports[best].t - t)) best = i;
    });
    onPick(best);
  };
  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    pickAt(e.clientX);
  };
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (e.currentTarget.hasPointerCapture(e.pointerId)) pickAt(e.clientX);
  };
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = e.key === "ArrowLeft" ? -1 : e.key === "ArrowRight" ? 1 : 0;
    if (step) {
      e.preventDefault();
      onPick(Math.max(0, Math.min(reports.length - 1, picked + step)));
    }
  };

  // Axis ticks every 15/30/60 s depending on the window.
  const tickStep = span <= 120 ? 15 : span <= 360 ? 30 : 60;
  const ticks: number[] = [];
  for (let t = Math.ceil(t0 / tickStep) * tickStep; t <= t1; t += tickStep) ticks.push(t);

  const attackEnd = replay.attack && replay.attack.victim === episode.id ? replay.attack.end : null;
  const cur = reports[picked];

  // Legend tallies for this window: reports per truth tag, check verdicts per letter.
  const truthCount = (k: ReportTruth) => reports.filter((r) => r.truth === k).length;
  const verdictCount = (letter: string) =>
    reports.reduce((n, r) => n + [...r.v].filter((x) => x === letter).length, 0);
  const dim = (n: number) => `flex items-center gap-1.5 ${n === 0 ? "opacity-45" : ""}`;

  return (
    <div className="select-none">
      <div className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-x-2">
        {/* Row names */}
        <div>
          {rows.map((row, i) => (
            <div
              key={row.name}
              className={`flex h-4 items-center truncate font-mono text-[10px] ${i < 2 ? "text-ink-300" : "text-ink-500"} ${
                i === 1 ? "mb-2" : "mb-1"
              }`}
            >
              {row.name}
            </div>
          ))}
        </div>

        {/* Cells */}
        <div
          ref={ref}
          role="slider"
          tabIndex={0}
          aria-label="Pick a report on the episode timeline"
          aria-valuemin={0}
          aria-valuemax={reports.length - 1}
          aria-valuenow={picked}
          aria-valuetext={cur ? `report at ${mmss(cur.t)}` : ""}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onKeyDown={onKeyDown}
          className="relative cursor-pointer touch-none rounded outline-none focus-visible:ring-2 focus-visible:ring-accent/60"
        >
          {/* Episode window: faint red shading behind every row. */}
          <div
            className="pointer-events-none absolute inset-y-0 bg-suspicious/5"
            style={{ left: pct(episode.start), width: `calc(${pct(episode.end)} - ${pct(episode.start)})` }}
          />
          {rows.map((row, i) => (
            <svg
              key={row.name}
              viewBox={`0 0 ${span} 1`}
              preserveAspectRatio="none"
              className={`block h-4 w-full rounded-sm bg-ink-950 ${i === 1 ? "mb-2" : "mb-1"}`}
            >
              {reports.map((r, j) => {
                const c = row.colour(r);
                return c ? <rect key={j} x={r.t - t0} y={0} width={widths[j]} height={1} fill={c} opacity={i < 2 ? 0.9 : 0.8} /> : null;
              })}
            </svg>
          ))}
          {attackEnd !== null && attackEnd >= t0 && attackEnd <= t1 && (
            <div className="pointer-events-none absolute inset-y-0 border-l border-dashed border-ink-100/70" style={{ left: pct(attackEnd) }}>
              <span className="absolute -top-4 left-1 whitespace-nowrap font-mono text-[9px] text-ink-100/80">attack end</span>
            </div>
          )}
          {cur && (
            <div
              className="pointer-events-none absolute inset-y-[-3px] w-0.5 -translate-x-1/2 bg-accent shadow-[0_0_6px_rgb(34_211_238/0.8)]"
              style={{ left: pct(cur.t) }}
            />
          )}
        </div>

        {/* Axis */}
        <span />
        <div className="relative mt-0.5 h-4 font-mono text-[9px] text-ink-500">
          {ticks.map((t) => (
            <span key={t} className="absolute -translate-x-1/2" style={{ left: pct(t) }}>
              {mmss(t)}
            </span>
          ))}
        </div>
      </div>

      {/* Legend */}
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[10px] text-ink-300">
        <span className="text-ink-500">Ground truth:</span>
        {(["injected", "honest", "after_attack"] as const).map((k) => (
          <span key={k} className={dim(truthCount(k))}>
            <span className="h-2 w-3 rounded-sm" style={{ background: TRUTH_HEX[k] }} />
            {TRUTH_TEXT[k]} <span className="font-mono">{truthCount(k)}</span>
          </span>
        ))}
        <span className="text-ink-500">Checks:</span>
        {Object.entries(VERDICT).map(([k, v]) => (
          <span key={k} className={dim(verdictCount(k))}>
            <span className="h-2 w-3 rounded-sm" style={{ background: v.hex }} />
            {v.text} <span className="font-mono">{verdictCount(k)}</span>
          </span>
        ))}
      </div>
    </div>
  );
}

// ---------- verdict table ----------

function VerdictTable({ report, checks, counts }: {
  report: Report;
  checks: CheckName[];
  counts: Record<string, { S: number; U: number }>;
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-xs">
        <thead>
          <tr className="border-b border-ink-700 font-mono text-[10px] uppercase tracking-wider text-ink-500">
            <th className="py-1.5 pr-3 font-normal">Check</th>
            <th className="py-1.5 pr-3 font-normal">Verdict</th>
            <th className="py-1.5 pr-3 font-normal">Reason</th>
            <th className="whitespace-nowrap py-1.5 font-normal" title="Across this episode's Suspicious reports">
              In episode S / U
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-ink-700/60">
          {checks.map((c, i) => {
            const v = VERDICT[report.v[i]] ?? { text: report.v[i] ?? "?", hex: "#93a4bd" };
            return (
              <tr key={c} className="align-top">
                <td className="py-2 pr-3 font-mono text-ink-100">{c}</td>
                <td className="whitespace-nowrap py-2 pr-3 font-medium" style={{ color: v.hex }}>
                  {v.text}
                </td>
                <td className="py-2 pr-3 leading-relaxed text-ink-300">{report.reasons?.[c] ?? "—"}</td>
                <td className="whitespace-nowrap py-2 font-mono text-ink-300">
                  <span className={counts[c].S ? "text-suspicious" : "text-ink-500"}>{counts[c].S}</span>
                  <span className="text-ink-500"> / </span>
                  <span className={counts[c].U ? "text-unknown" : "text-ink-500"}>{counts[c].U}</span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// ---------- episode detail ----------

const EPISODE_TRUTH_WHY: Record<NonNullable<Episode["truth"]>, string> = {
  attack: "contains messages the attacker injected.",
  after_attack:
    "only the real drone, after its attack ended (it jumps back to its true position). This doesn't count as a catch.",
  false_alarm: "only honest messages: a false alarm.",
};

function EpisodeDetail({ item }: { item: AlertItem }) {
  const { replay, episode: e, entry } = item;
  const checks = replay.checks;

  // This ID's reports on the timeline window, and the episode's own Suspicious reports.
  const reports = useMemo(
    () =>
      replay.reports
        .filter((r) => r.id === e.id && r.t >= e.start - PAD_S && r.t <= e.end + PAD_S)
        .sort((a, b) => a.t - b.t),
    [replay, e],
  );
  const inEpisode = useMemo(
    () => reports.filter((r) => r.t >= e.start && r.t <= e.end && r.label === "suspicious"),
    [reports, e],
  );
  const counts = useMemo(() => {
    const out: Record<string, { S: number; U: number }> = {};
    checks.forEach((c, i) => {
      out[c] = { S: 0, U: 0 };
      for (const r of inEpisode) {
        if (r.v[i] === "S") out[c].S += 1;
        if (r.v[i] === "U") out[c].U += 1;
      }
    });
    return out;
  }, [checks, inEpisode]);

  // Default pick: the episode's first Suspicious report (the onset).
  const onset = Math.max(0, reports.indexOf(inEpisode[0]));
  const [picked, setPicked] = useState(onset);
  const report = reports[picked];

  // Clone and replay attacks put a second transmitter on the victim's ID.
  const sharedId =
    ["clone", "replay", "replay_sametime"].includes(replay.type) && replay.attack?.victim === e.id;

  return (
    <div className="space-y-4">
      {/* Header */}
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <SeverityBadge severity={e.severity} />
          <LabelBadge label="suspicious" />
          <h2 className="font-mono text-base font-semibold text-ink-100">{e.id}</h2>
          <span className="text-sm text-ink-300">{entry.title}</span>
          <TruthTag truth={e.truth} />
          {entry.posthoc && <PostHocBadge />}
        </div>
        <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11px] text-ink-500">
          <span>
            {mmss(e.start)}–{mmss(e.end)} ({utc(replay.t0 + e.start)}–{utc(replay.t0 + e.end)} UTC)
          </span>
          <span>{Math.round(e.end - e.start)} s</span>
          <span>{e.reports} Suspicious reports</span>
          <span>
            started by <span className="text-ink-300">{e.onset_checks.join(", ")}</span>
          </span>
          <span>seed {replay.source.seed}</span>
          <a href={`#/lab/${encodeURIComponent(entry.id)}`} className="text-accent hover:underline">
            open in Attack lab
          </a>
        </div>
        {e.truth && (
          <p className="mt-1.5 text-xs text-ink-300">
            <span className="text-ink-500">Ground truth (SkyTrust doesn't see this): </span>
            {EPISODE_TRUTH_WHY[e.truth]}
          </p>
        )}
        {sharedId && (
          <p className="mt-2 rounded-md border border-ink-700 bg-ink-950/60 px-3 py-2 text-xs leading-relaxed text-ink-300">
            <span className="font-semibold text-ink-100">SkyTrust labels the ID, not the transmitter.</span> In a{" "}
            {replay.type === "clone" ? "clone" : "replay"} attack two transmitters share {e.id}, so the whole ID is
            treated as compromised. Flags on the real drone's own reports during the attack are expected, not false
            alarms.
          </p>
        )}
      </div>

      {/* Timeline */}
      <section className="rounded-lg border border-ink-700 bg-ink-900/90 p-3 pt-5">
        <div className="mb-6 flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="font-mono text-[11px] uppercase tracking-[0.18em] text-ink-300">Episode timeline</h3>
          <span className="text-[10px] text-ink-500">
            One column per report under {e.id}, {PAD_S} s either side. Click, drag or use the arrow keys to pick a report.
          </span>
        </div>
        <EpisodeTimeline
          replay={replay}
          episode={e}
          reports={reports}
          checks={checks}
          picked={picked}
          onPick={setPicked}
        />
      </section>

      {/* Verdict table */}
      {report && (
        <section className="rounded-lg border border-ink-700 bg-ink-900/90 p-3">
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <h3 className="font-mono text-[11px] uppercase tracking-[0.18em] text-ink-300">8-check verdicts</h3>
            <span className="font-mono text-[11px] text-ink-100">report at {mmss(report.t)}</span>
            {picked === onset && <span className="font-mono text-[10px] text-ink-500">(episode onset)</span>}
            <LabelBadge label={report.label} />
            {report.truth && (
              <span className="flex items-center gap-1.5 text-[11px]" style={{ color: TRUTH_HEX[report.truth] }}>
                <span className="h-2 w-3 rounded-sm" style={{ background: TRUTH_HEX[report.truth] }} />
                {TRUTH_TEXT[report.truth]}
              </span>
            )}
          </div>
          {report.combined && (
            <p className="mb-2 text-xs text-ink-300">
              <span className="text-ink-500">Combiner: </span>
              {report.combined}
            </p>
          )}
          <VerdictTable report={report} checks={checks} counts={counts} />
        </section>
      )}
    </div>
  );
}

// ---------- page ----------

function AlertsView({ items }: { items: AlertItem[] }) {
  const [selected, select, missing] = useSelected(items);
  const item = items.find((a) => a.key === selected);
  const replays = new Set(items.map((a) => a.entry.id)).size;

  return (
    <div className="grid gap-5 xl:grid-cols-[340px_minmax(0,1fr)]">
      <aside className="space-y-4">
        <EpisodeList items={items} selected={selected} onSelect={select} />
        <div className="space-y-1.5 border-t border-ink-700 pt-3 text-[11px] text-ink-300">
          <p className="text-ink-500">
            {items.length} episodes from {replays} replays. Unknown is never an alert. Episode truth tags come from the
            evaluation, not from SkyTrust.
          </p>
        </div>
      </aside>
      <section className="min-w-0">
        {item ? (
          // key: a new episode resets the picked report to its onset
          <EpisodeDetail key={item.key} item={item} />
        ) : (
          <EmptyState title={missing ? "That alert isn't here" : "No episode selected"}>
            {missing ? (
              <>
                This link asks for episode <span className="font-mono text-ink-100">{missing}</span>, which isn't in
                the exported replays.{" "}
              </>
            ) : null}
            Pick an episode on the left to see each check's verdict and the episode timeline.
          </EmptyState>
        )}
      </section>
    </div>
  );
}

export function Alerts() {
  const state = useAsync(loadAlerts);
  return (
    <>
      <PageHeader
        title="Alerts"
        sub={`Stretches of ${LABEL_TEXT.suspicious} reports on one aircraft, ended by a gap of more than 10 s. Display only.`}
      />
      <Loaded state={state} what="the alert episodes from every replay" tall>
        {(items) =>
          items.length === 0 ? (
            <EmptyState title="No alerts">
              None of the exported replays has a {LABEL_TEXT.suspicious} report, so there are no episodes to list.
              Unknown is never an alert.
            </EmptyState>
          ) : (
            <AlertsView items={items} />
          )
        }
      </Loaded>
    </>
  );
}
