// Results tables: type x check, predicted vs actual, every missed event, and
// the false-alarm panel. All values come straight from results.json.

import { Fragment, useId, useState, type ReactNode } from "react";

import type { CheckName, ReplayIndexEntry, Results, TypeRow } from "../../data/types";
import { NoteBadge, PostHocBadge } from "../../components/ui";
import { CAUGHT_HEX, MISSED_FILL, SUSPICIOUS_RGB, posthocOnlyTypes } from "./shared";

const th = "py-2 pr-3 font-normal";
const checkTitle = (c: CheckName) => c.replace("_", " ");

// ---------- type x check ----------

/** Cell shade: share of the type's events this check flagged (one hue, darker = more). */
function shade(n: number, of: number) {
  return n === 0 ? undefined : `rgb(${SUSPICIOUS_RGB} / ${(0.1 + 0.5 * (n / of)).toFixed(2)})`;
}

function CheckRow({ t, checks, posthoc }: { t: TypeRow; checks: CheckName[]; posthoc?: boolean }) {
  return (
    <tr className="border-b border-ink-700/50">
      <td className="py-1.5 pr-3 font-sans text-sm text-ink-100">
        <span className="flex items-center gap-2">
          {t.name}
          {posthoc && <PostHocBadge />}
        </span>
      </td>
      {checks.map((c) => (
        <td key={c} className="p-0.5 text-center">
          <div
            className={`rounded px-1 py-1 ${t.per_check[c] ? "text-ink-100" : "text-ink-500"}`}
            style={{ background: shade(t.per_check[c], t.events) }}
            title={`${checkTitle(c)} flagged ${t.per_check[c]} of ${t.events} ${t.name} events`}
          >
            {t.per_check[c] || "·"}
          </div>
        </td>
      ))}
      <td className="py-1.5 pl-3 text-right text-ink-100">
        {t.caught}/{t.events}
      </td>
    </tr>
  );
}

export function CheckTable({ res }: { res: Results }) {
  const checks = res.provenance.checks;
  const extra = posthocOnlyTypes(res);
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[720px] text-left font-mono text-xs">
        <thead className="text-ink-500">
          <tr className="border-b border-ink-700">
            <th className={th}>Type</th>
            {checks.map((c) => (
              <th key={c} className="px-0.5 py-2 text-center font-normal">
                {checkTitle(c)}
              </th>
            ))}
            <th className="py-2 pl-3 text-right font-normal">Combined</th>
          </tr>
        </thead>
        <tbody>
          {res.headline.types.map((t) => (
            <CheckRow key={t.type} t={t} checks={checks} />
          ))}
          {extra.length > 0 && (
            <tr>
              <td colSpan={checks.length + 2} className="pt-4" />
            </tr>
          )}
          {extra.map((t) => (
            <CheckRow key={t.type} t={t} checks={checks} posthoc />
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-[11px] text-ink-500">
        Events (of 24) where each check labelled a falsified message Suspicious, strict count. A check that is quiet
        on a type is not a failure: each check is built for certain attacks. The post-hoc row comes from a separate run
        with the new rule on.
      </p>
    </div>
  );
}

// ---------- predicted vs actual ----------

/** 0..N track: grey band = predicted range, filled dot = strict, ring = pre-registered count. */
function RangeTrack({ lo, hi, strict, prereg, of }: { lo: number; hi: number; strict: number; prereg: number; of: number }) {
  const pct = (n: number) => `${(n / of) * 100}%`;
  return (
    <div className="relative h-4 w-40" aria-label={`predicted ${lo}-${hi}, caught ${strict}`}>
      <div className="absolute inset-x-0 top-1/2 h-px bg-ink-700" />
      <div
        className="absolute top-0.5 bottom-0.5 rounded-sm bg-ink-300/25"
        style={{ left: pct(lo), width: `max(4px, ${pct(hi - lo)})` }}
      />
      {prereg !== strict && (
        <div
          className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-[1.5px] border-ink-100"
          style={{ left: pct(prereg) }}
        />
      )}
      <div
        className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-ink-900"
        style={{ left: pct(strict), background: CAUGHT_HEX }}
      />
    </div>
  );
}

export function PredictionTable({ res }: { res: Results }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[720px] text-left font-mono text-xs">
        <thead className="text-ink-500">
          <tr className="border-b border-ink-700">
            <th className={th}>Type</th>
            <th className={th}>Caught: predicted vs actual</th>
            <th className={`${th} text-right`}>Predicted</th>
            <th className={`${th} text-right`}>Actual</th>
            <th className={th}>Count prediction</th>
            <th className={`${th} text-right`}>Predicted delay</th>
            <th className="py-2 text-right font-normal">Actual median / max</th>
          </tr>
        </thead>
        <tbody>
          {res.headline.types.map((t) => {
            const p = t.predicted;
            const [lo, hi] = p?.caught ?? [0, 0];
            return (
              <tr key={t.type} className="border-b border-ink-700/50 text-ink-300">
                <td className="py-2 pr-3 font-sans text-sm text-ink-100">{t.name}</td>
                <td className="py-2 pr-3">
                  {p && <RangeTrack lo={lo} hi={hi} strict={t.caught} prereg={t.caught_preregistered} of={t.events} />}
                </td>
                <td className="py-2 pr-3 text-right">{p ? (lo === hi ? lo : `${lo}–${hi}`) : "–"}</td>
                <td className="py-2 pr-3 text-right text-ink-100">
                  {t.caught}
                  {t.caught_preregistered !== t.caught && (
                    <span className="text-ink-500"> [{t.caught_preregistered}]</span>
                  )}
                </td>
                <td className="py-2 pr-3">
                  {t.prediction_held === undefined ? "–" : t.prediction_held ? "✓ held" : <NoteBadge>wrong</NoteBadge>}
                </td>
                <td className="py-2 pr-3 text-right">{p?.delay ?? "–"}</td>
                <td className="py-2 text-right text-ink-100">
                  {t.delay_median_s ?? "–"} / {t.delay_max_s ?? "–"} s
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="mt-2 text-[11px] text-ink-500">
        Predictions committed at {res.provenance.predictions_committed}, before any attack run; thresholds frozen at{" "}
        {res.provenance.thresholds_frozen}. Actual is the strict count; [brackets] give the pre-registered count where
        it differs (ring on the track). Held/wrong is as recorded in NOTES.md, judged on the caught count. The
        post-hoc type had no prediction.
      </p>
    </div>
  );
}

// ---------- misses ----------
// One collapsed summary row per attack type; expanding it lists every event.

type Miss = Results["misses"]["events"][number];

/** "28–180 m", "82 s" when all equal, null when nothing was recorded (replays have no size). */
function rangeText(values: number[], unit: string): string | null {
  if (values.length === 0) return null;
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  return lo === hi ? `${lo} ${unit}` : `${lo}–${hi} ${unit}`;
}

const sizesOf = (rows: Miss[]) => rows.flatMap((m) => (m.size_m === null ? [] : [m.size_m]));

/** The network tolerance as the Python reasons state it, "network tolerance (190 m)".
 *  Read from results.json so no threshold is typed into the frontend; null = no bars. */
function networkTolerance(rows: Miss[]): number | null {
  for (const m of rows) {
    const hit = /network tolerance \((\d+(?:\.\d+)?) m\)/.exec(m.why);
    if (hit) return Number(hit[1]);
  }
  return null;
}

/** The type's reasons as one sentence; counts are added only when they differ. */
function reasonSentence(rows: Miss[]): string {
  const counts = new Map<string, number>();
  for (const m of rows) counts.set(m.why, (counts.get(m.why) ?? 0) + 1);
  const text =
    counts.size === 1 ? rows[0].why : [...counts].map(([why, n]) => `${n} ${why}`).join("; ");
  return `${text[0].toUpperCase()}${text.slice(1)}.`;
}

/** 0..max track: band = range of missed sizes, dot = one event, white line = tolerance. */
function SizeBar({ sizes, tolerance, max }: { sizes: number[]; tolerance: number; max: number }) {
  const pct = (n: number) => `${(n / max) * 100}%`;
  const lo = Math.min(...sizes);
  const hi = Math.max(...sizes);
  const label = `Missed sizes ${rangeText(sizes, "m")}; network tolerance ${tolerance} m`;
  return (
    <span role="img" aria-label={label} title={label} className="relative block h-4 w-full">
      <span className="absolute inset-x-0 top-1/2 h-px bg-ink-700" />
      <span
        className="absolute top-1/2 h-2 -translate-y-1/2 rounded-sm"
        style={{ left: pct(lo), width: pct(hi - lo), background: MISSED_FILL, opacity: 0.45 }}
      />
      {sizes.map((n, i) => (
        <span
          key={i}
          className="absolute top-1/2 h-1.5 w-1.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-missed"
          style={{ left: pct(n) }}
        />
      ))}
      <span className="absolute inset-y-0 w-0.5 -translate-x-1/2 bg-ink-100" style={{ left: pct(tolerance) }} />
    </span>
  );
}

/** Every missed event of one type: sans for text, mono for event IDs and numbers. */
function MissEvents({ rows, replays }: { rows: Miss[]; replays: ReplayIndexEntry[] }) {
  const cell = "py-2.5 pr-4 align-top";
  const num = `${cell} whitespace-nowrap text-right font-mono`;
  return (
    <div className="overflow-x-auto pb-3 sm:pl-6">
      <table className="w-full min-w-[540px] text-left text-xs text-ink-300">
        <thead className="text-ink-500">
          <tr>
            <th className="py-2 pr-4 font-normal">Event</th>
            <th className="py-2 pr-4 font-normal">Variant</th>
            <th className="py-2 pr-4 text-right font-normal">Size</th>
            <th className="py-2 pr-4 text-right font-normal">Length</th>
            <th className="py-2 font-normal">Why no check could see it</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((m, i) => {
            const replay = replays.find((r) => r.run === m.run && r.attack_id === m.attack_id);
            // Print a reason once per stretch of identical reasons (rowSpan), not 13 times.
            const repeated = i > 0 && rows[i - 1].why === m.why;
            let span = 1;
            while (rows[i + span]?.why === m.why) span++;
            return (
              <tr key={`${m.run}-${m.attack_id}`} className="border-t border-ink-700/40">
                <td className={`${cell} whitespace-nowrap`}>
                  <span className="font-mono text-ink-100">
                    s{m.seed} {m.attack_id}
                  </span>
                  {replay && (
                    <a href={`#/lab/${encodeURIComponent(replay.id)}`} className="ml-2 text-accent hover:underline">
                      replay
                    </a>
                  )}
                </td>
                <td className={`${cell} whitespace-nowrap`}>{m.variant}</td>
                <td className={num}>{m.size_m === null ? "–" : `${m.size_m} m`}</td>
                <td className={num}>{m.duration_s} s</td>
                {!repeated && (
                  <td rowSpan={span} className="py-2.5 align-top leading-relaxed">
                    {m.why}
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// Summary columns from sm up; on a phone the cells wrap under the type name.
const missCols = "sm:grid sm:grid-cols-[minmax(0,1fr)_3.5rem_5.5rem_5.5rem_8rem] sm:items-center sm:gap-x-3";

function MissGroup({ name, rows, replays, tolerance, max }: {
  name: string;
  rows: Miss[];
  replays: ReplayIndexEntry[];
  tolerance: number | null;
  max: number;
}) {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const sizes = sizesOf(rows);
  const num = "whitespace-nowrap font-mono text-xs text-ink-100 sm:text-right";
  const phoneLabel = "font-sans text-ink-500 sm:hidden";
  return (
    <li className="border-b border-ink-700/50">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen(!open)}
        className="block w-full cursor-pointer rounded py-3 text-left hover:bg-ink-850 focus-visible:outline-2 focus-visible:outline-accent"
      >
        <span className={`flex flex-wrap items-center gap-x-4 gap-y-1.5 ${missCols}`}>
          <span className="flex w-full items-start gap-2 text-sm text-ink-100">
            <svg
              viewBox="0 0 16 16"
              aria-hidden="true"
              className={`mt-0.5 h-4 w-4 shrink-0 text-ink-300 transition-transform ${open ? "rotate-90" : ""}`}
            >
              <path d="M6 4l4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.5" />
            </svg>
            {name}
          </span>
          <span className={num}>
            <span className={phoneLabel}>Missed </span>
            {rows.length}
          </span>
          <span className={num}>
            <span className={phoneLabel}>Size </span>
            {rangeText(sizes, "m") ?? "–"}
          </span>
          <span className={num}>
            <span className={phoneLabel}>Length </span>
            {rangeText(rows.map((m) => m.duration_s), "s")}
          </span>
          <span className="block w-full">
            {sizes.length > 0 && tolerance !== null ? (
              <SizeBar sizes={sizes} tolerance={tolerance} max={max} />
            ) : (
              <span className="text-[11px] text-ink-300">No size to compare</span>
            )}
          </span>
        </span>
        <span className="mt-1.5 block text-xs leading-relaxed text-ink-300 sm:pl-6">{reasonSentence(rows)}</span>
      </button>
      <div id={panelId} hidden={!open}>
        {open && <MissEvents rows={rows} replays={replays} />}
      </div>
    </li>
  );
}

export function MissesTable({ res, replays }: { res: Results; replays: ReplayIndexEntry[] }) {
  const all = res.misses.events;
  if (all.length === 0) {
    return <p className="text-sm text-ink-300">No missed events: every headline attack was caught.</p>;
  }

  // Headline order; a type the headline doesn't list still gets a row, so no event can vanish.
  const names = new Map(res.headline.types.map((t) => [t.type, t.name]));
  const types = [...new Set([...names.keys(), ...all.map((m) => m.type)])];
  const groups = types
    .map((type) => ({
      type,
      rows: all.filter((m) => m.type === type).sort((a, b) => (a.size_m ?? 0) - (b.size_m ?? 0)),
    }))
    .filter((g) => g.rows.length > 0);

  // One scale for every bar, so rows compare; a little room right of the tolerance line.
  const tolerance = networkTolerance(all);
  const max = Math.max(tolerance ?? 0, ...sizesOf(all)) * 1.1;

  return (
    <div>
      <div className={`hidden border-b border-ink-700 pb-2 text-xs text-ink-500 ${missCols}`}>
        <span className="pl-6">Type</span>
        <span className="text-right">Missed</span>
        <span className="text-right">Size</span>
        <span className="text-right">Length</span>
        <span>{tolerance !== null && `Size vs ${tolerance} m`}</span>
      </div>
      <ul>
        {groups.map((g) => (
          <MissGroup
            key={g.type}
            name={names.get(g.type) ?? g.type}
            rows={g.rows}
            replays={replays}
            tolerance={tolerance}
            max={max}
          />
        ))}
      </ul>
      <p className="mt-2 text-[11px] text-ink-500">
        {all.length} of {res.headline.events.length} headline events, strict count. Click a type to list its events.
        Size is the final offset (drift, position only) or the drag (GPS spoof).
        {tolerance !== null &&
          ` Bars: each dot is one missed event, the white line is the network check's ${tolerance} m tolerance.`}{" "}
        Reasons from {res.misses.source_why}.
      </p>
    </div>
  );
}

// ---------- false alarms ----------

export function FalseAlarmPanel({ res }: { res: Results }) {
  const h = res.headline.false_alarms;
  const p = res.posthoc.false_alarms;
  const a = res.aircraft.false_alarms;
  const seedText = (s: number[]) => `seeds ${s.join(", ")}`;

  return (
    <div className="space-y-3 text-sm">
      <Row
        value={h.suspicious}
        title="Headline drone runs"
        sub={`${seedText(res.provenance.headline_seeds)} · ${h.honest_messages.toLocaleString()} honest messages, ${h.clean_drone_messages.toLocaleString()} on clean drones`}
      />
      <Row
        value={p.suspicious}
        title={
          <span className="flex items-center gap-2">
            Post-hoc drone runs <PostHocBadge />
          </span>
        }
        sub={`${seedText(res.provenance.posthoc_seeds)} · ${p.honest_messages.toLocaleString()} honest messages`}
      >
        {p.cases.length > 0 && (
          <ul className="mt-2 space-y-1.5">
            {p.cases.map((c) => (
              <li key={`${c.run}-${c.id}`} className="rounded border border-ink-700 bg-ink-950/60 px-2.5 py-1.5 text-xs">
                <div className="font-mono text-ink-100">
                  {c.id} <span className="text-ink-500">· {c.run}</span>
                </div>
                <div className="text-ink-300">
                  {c.clean_drone ? "Clean drone" : `Attacked drone, ${c.seconds_before_attack.toLocaleString()} s before its attack`}
                  : {c.reason}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Row>
      <Row
        value={`${a.aircraft}/${a.of_aircraft}`}
        title="Real aircraft (Mendeley ADS-B dataset)"
        sub={`aircraft with a false alarm, ${a.rows} rows, ${a.split}`}
      >
        <p className="mt-1 text-xs text-ink-300">{a.note}.</p>
      </Row>
    </div>
  );
}

function Row({ value, title, sub, children }: {
  value: number | string;
  title: ReactNode;
  sub: string;
  children?: ReactNode;
}) {
  return (
    <div className="flex gap-3 border-b border-ink-700/50 pb-3 last:border-0 last:pb-0">
      <div className="w-14 shrink-0 text-right font-mono text-xl font-semibold text-ink-100">{value}</div>
      <div className="min-w-0 flex-1">
        <div className="text-ink-100">{title}</div>
        <div className="font-mono text-[11px] text-ink-500">{sub}</div>
        {children && <Fragment>{children}</Fragment>}
      </div>
    </div>
  );
}
