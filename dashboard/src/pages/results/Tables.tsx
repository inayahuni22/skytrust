// Results tables: type x check, predicted vs actual, every missed event, and
// the false-alarm panel. All values come straight from results.json.

import { Fragment, type ReactNode } from "react";

import type { CheckName, ReplayIndexEntry, Results, TypeRow } from "../../data/types";
import { NoteBadge, PostHocBadge } from "../../components/ui";
import { CAUGHT_HEX, SUSPICIOUS_RGB, posthocOnlyTypes } from "./shared";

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

export function MissesTable({ res, replays }: { res: Results; replays: ReplayIndexEntry[] }) {
  const order = res.headline.types.map((t) => t.type);
  const names = new Map(res.headline.types.map((t) => [t.type, t.name]));
  const rows = [...res.misses.events].sort(
    (a, b) => order.indexOf(a.type) - order.indexOf(b.type) || (a.size_m ?? 0) - (b.size_m ?? 0),
  );
  const replayFor = (run: string, attackId: string) =>
    replays.find((r) => r.run === run && r.attack_id === attackId);

  // Print a reason once per run of identical reasons (rowSpan), not 13 times.
  const span = rows.map((r, i) => {
    if (i > 0 && rows[i - 1].why === r.why && rows[i - 1].type === r.type) return 0;
    let n = 1;
    while (i + n < rows.length && rows[i + n].why === r.why && rows[i + n].type === r.type) n++;
    return n;
  });

  if (rows.length === 0) {
    return <p className="text-sm text-ink-300">No missed events: every headline attack was caught.</p>;
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[720px] text-left font-mono text-xs">
        <thead className="text-ink-500">
          <tr className="border-b border-ink-700">
            <th className={th}>Type</th>
            <th className={th}>Event</th>
            <th className={th}>Variant</th>
            <th className={`${th} text-right`}>Size</th>
            <th className={`${th} text-right`}>Length</th>
            <th className="py-2 font-normal">Why no check could see it</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((m, i) => {
            const replay = replayFor(m.run, m.attack_id);
            return (
              <tr key={`${m.run}-${m.attack_id}`} className={`text-ink-300 ${i === 0 || rows[i - 1].type !== m.type ? "border-t border-ink-700" : ""}`}>
                <td className="py-1.5 pr-3 align-top font-sans text-sm text-ink-100">
                  {(i === 0 || rows[i - 1].type !== m.type) && (names.get(m.type) ?? m.type)}
                </td>
                <td className="whitespace-nowrap py-1.5 pr-3">
                  s{m.seed} {m.attack_id}
                  {replay && (
                    <a href={`#/lab/${encodeURIComponent(replay.id)}`} className="ml-2 text-accent hover:underline">
                      replay
                    </a>
                  )}
                </td>
                <td className="whitespace-nowrap py-1.5 pr-3">{m.variant}</td>
                <td className="whitespace-nowrap py-1.5 pr-3 text-right">{m.size_m === null ? "–" : `${m.size_m} m`}</td>
                <td className="whitespace-nowrap py-1.5 pr-3 text-right">{m.duration_s} s</td>
                {span[i] > 0 && (
                  <td rowSpan={span[i]} className="py-1.5 align-top font-sans text-xs leading-relaxed text-ink-300">
                    {m.why}
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="mt-2 text-[11px] text-ink-500">
        {rows.length} of {res.headline.events.length} headline events, strict count. Size is the final offset (drift,
        position only) or the drag (GPS spoof). Reasons from {res.misses.source_why}.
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
