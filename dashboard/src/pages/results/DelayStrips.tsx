// Detection delay per type: one dot per caught event (strict), a tick at the
// median, and a grey band for the pre-registered delay prediction.
// The x axis is symlog: it is linear near 0 (jumps are caught in 0-2 s) and
// logarithmic further out (GPS spoofs take 100-230 s), and unlike a log axis
// it can show a 0 s delay. The post-hoc type sits below a divider, hollow dots.

import {
  CartesianGrid, ReferenceArea, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis,
} from "recharts";

import type { EventRow, Results, TypeRow } from "../../data/types";
import {
  AXIS_TEXT, CAUGHT_HEX, GRID, MUTED_TEXT, PRIMARY_TEXT, SURFACE, Swatch, TipBox, axisTick, posthocOnlyTypes,
} from "./shared";

interface Dot {
  x: number; // delay in seconds
  y: number; // row position + a small fixed jitter
  type: string;
  ev: EventRow;
}

interface Strip {
  y: number;
  t: TypeRow;
  posthoc: boolean;
  dots: Dot[];
  band: [number, number] | null; // predicted delay range in seconds
}

/** "0 s", "0-1 s", "<= 3 s", "20-90 s" -> [lo, hi]. null if it can't be read. */
export function parseDelayRange(text: string | undefined): [number, number] | null {
  if (!text) return null;
  const le = text.match(/<=\s*([\d.]+)/);
  if (le) return [0, Number(le[1])];
  const range = text.match(/([\d.]+)\s*-\s*([\d.]+)/);
  if (range) return [Number(range[1]), Number(range[2])];
  const one = text.match(/([\d.]+)/);
  return one ? [Number(one[1]), Number(one[1])] : null;
}

// Fixed (not random) vertical spread so equal delays don't hide each other.
const jitter = (k: number) => (((k * 0.618034) % 1) - 0.5) * 0.5;

function buildStrips(res: Results): Strip[] {
  const strips: Strip[] = [];
  const add = (t: TypeRow, events: EventRow[], y: number, posthoc: boolean) => {
    const dots = events
      .filter((e) => e.type === t.type && e.caught && e.delay_s !== null)
      .map((ev, k) => ({ x: ev.delay_s as number, y: y + jitter(k), type: t.name, ev }));
    strips.push({ y, t, posthoc, dots, band: parseDelayRange(t.predicted?.delay) });
  };
  res.headline.types.forEach((t, i) => add(t, res.headline.events, i, false));
  // Leave one empty row as a gap before the post-hoc types.
  posthocOnlyTypes(res).forEach((t, i) => add(t, res.posthoc.events, res.headline.types.length + 1 + i, true));
  return strips;
}

function DotTip({ active, payload }: { active?: boolean; payload?: { payload: Dot }[] }) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  if (!d.ev) return null; // median ticks carry no event
  return (
    <TipBox title={`${d.type} · seed ${d.ev.seed} ${d.ev.attack_id}`}>
      {d.x} s
      <div className="font-sans text-ink-300">
        {d.ev.variant} · caught by {d.ev.checks.join(", ")}
      </div>
    </TipBox>
  );
}

const TICKS = [0, 1, 2, 5, 10, 20, 50, 100, 200];

export function DelayStrips({ res }: { res: Results }) {
  const strips = buildStrips(res);
  const last = strips[strips.length - 1].y;
  const byY = new Map(strips.map((s) => [s.y, s]));
  const headlineDots = strips.filter((s) => !s.posthoc).flatMap((s) => s.dots);
  const posthocDots = strips.filter((s) => s.posthoc).flatMap((s) => s.dots);
  const medians = strips
    .filter((s) => s.t.delay_median_s !== null)
    .map((s) => ({ x: s.t.delay_median_s as number, y: s.y }));
  const gapY = res.headline.types.length; // the empty row

  // Row label: type name, then "caught/events · median".
  const RowTick = ({ x, y, payload }: { x?: number; y?: number; payload?: { value: number } }) => {
    const s = payload ? byY.get(payload.value) : undefined;
    if (!s || x === undefined || y === undefined) return null;
    return (
      <g transform={`translate(${x},${y})`}>
        <text textAnchor="end" x={-8} y={-3} fill={PRIMARY_TEXT} fontSize={12}>
          {s.t.name}
        </text>
        <text textAnchor="end" x={-8} y={11} fill={AXIS_TEXT} fontSize={10} fontFamily="var(--font-mono)">
          {s.posthoc ? "post-hoc · " : ""}
          {s.t.caught}/{s.t.events} caught · median {s.t.delay_median_s ?? "–"} s
        </text>
      </g>
    );
  };

  return (
    <div>
      <div className="mb-2 flex flex-wrap gap-x-4 gap-y-1">
        <Swatch colour={CAUGHT_HEX} kind="ring">One caught event</Swatch>
        <span className="flex items-center gap-1.5 text-[11px] text-ink-300">
          <span className="inline-block h-3 w-0.5 bg-ink-100" /> Median
        </span>
        <Swatch colour="rgb(147 164 189 / 0.22)">Predicted delay (pre-registered)</Swatch>
        <span className="flex items-center gap-1.5 text-[11px] text-ink-300">
          <span className="inline-block h-2.5 w-2.5 rounded-full border-[1.5px] border-accent" /> Post-hoc (hollow)
        </span>
      </div>
      <ResponsiveContainer width="100%" height={(last + 1) * 44 + 40}>
        <ScatterChart margin={{ top: 8, right: 16, bottom: 18, left: 0 }}>
          <CartesianGrid horizontal={false} stroke={GRID} />
          <XAxis
            type="number"
            dataKey="x"
            scale="symlog"
            domain={[0, 250]}
            ticks={TICKS}
            tick={axisTick}
            stroke={GRID}
            tickLine={false}
            label={{ value: "detection delay (s, symlog scale)", position: "insideBottom", offset: -12, fill: MUTED_TEXT, fontSize: 11 }}
          />
          <YAxis
            type="number"
            dataKey="y"
            domain={[-0.6, last + 0.6]}
            ticks={strips.map((s) => s.y)}
            reversed
            width={250}
            tick={<RowTick />}
            stroke={GRID}
            tickLine={false}
            interval={0}
          />
          {/* Predicted ranges first so dots draw on top. A single-value
              prediction ("0 s") gets a thin visible sliver. */}
          {strips.map(
            (s) =>
              s.band && (
                <ReferenceArea
                  key={`band-${s.y}`}
                  x1={s.band[0]}
                  x2={Math.max(s.band[1], s.band[0] + 0.15)}
                  y1={s.y - 0.38}
                  y2={s.y + 0.38}
                  fill="rgb(147 164 189)"
                  fillOpacity={0.22}
                  stroke="none"
                  ifOverflow="hidden"
                />
              ),
          )}
          {/* Solid hairline between the headline and the post-hoc rows. */}
          {posthocDots.length > 0 && <ReferenceLine y={gapY} stroke={AXIS_TEXT} strokeOpacity={0.5} />}
          <Tooltip content={<DotTip />} cursor={false} />
          <Scatter
            data={headlineDots}
            isAnimationActive={false}
            shape={(p: { cx?: number; cy?: number }) => (
              <circle cx={p.cx} cy={p.cy} r={4} fill={CAUGHT_HEX} fillOpacity={0.85} stroke={SURFACE} strokeWidth={1.5} />
            )}
          />
          <Scatter
            data={posthocDots}
            isAnimationActive={false}
            shape={(p: { cx?: number; cy?: number }) => (
              <circle cx={p.cx} cy={p.cy} r={3.5} fill={SURFACE} stroke={CAUGHT_HEX} strokeWidth={1.5} />
            )}
          />
          <Scatter
            data={medians}
            isAnimationActive={false}
            shape={(p: { cx?: number; cy?: number }) => (
              <line x1={p.cx} x2={p.cx} y1={(p.cy ?? 0) - 15} y2={(p.cy ?? 0) + 15} stroke={PRIMARY_TEXT} strokeWidth={2} />
            )}
          />
        </ScatterChart>
      </ResponsiveContainer>
      <p className="mt-1 text-[11px] text-ink-500">
        Delay = time from attack start to the first falsified message labelled Suspicious. Missed events have no delay
        and are not drawn.
      </p>
    </div>
  );
}
