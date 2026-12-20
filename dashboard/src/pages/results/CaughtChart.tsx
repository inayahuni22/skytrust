// Caught vs missed per attack type: one stacked horizontal bar per type
// (strict count). The post-hoc type is drawn in its own box below, hatched,
// with the same 0-24 scale, so it can't be read as part of the headline.

import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import type { Results } from "../../data/types";
import { PostHocBadge } from "../../components/ui";
import {
  CAUGHT_HEX, GRID, HatchDefs, MISSED_FILL, SURFACE, Swatch, TipBox, axisTick, posthocOnlyTypes,
} from "./shared";

interface Row {
  name: string;
  caught: number;
  missed: number;
  events: number;
  prereg?: number; // pre-registered count, when it differs from strict
  label: string; // direct label at the bar end
  note?: string;
}

const ROW_H = 30;
const Y_WIDTH = 220;

function RowTip({ active, payload }: { active?: boolean; payload?: { payload: Row }[] }) {
  if (!active || !payload?.length) return null;
  const r = payload[0].payload;
  return (
    <TipBox title={r.name}>
      {r.caught} caught · {r.missed} missed · of {r.events}
      {r.prereg !== undefined && (
        <div className="font-sans text-ink-300">pre-registered count: {r.prereg}</div>
      )}
      {r.note && <div className="font-sans text-ink-300">{r.note}</div>}
    </TipBox>
  );
}

function Bars({ rows, max, hatched }: { rows: Row[]; max: number; hatched?: boolean }) {
  const fill = hatched ? "url(#st-hatch-caught)" : CAUGHT_HEX;
  return (
    <ResponsiveContainer width="100%" height={rows.length * ROW_H + 28}>
      <BarChart data={rows} layout="vertical" margin={{ top: 0, right: 0, bottom: 0, left: 0 }} barCategoryGap={6}>
        {hatched && <HatchDefs id="st-hatch-caught" colour={CAUGHT_HEX} />}
        <CartesianGrid horizontal={false} stroke={GRID} />
        <XAxis type="number" domain={[0, max]} ticks={[0, 6, 12, 18, 24]} tick={axisTick} stroke={GRID} tickLine={false} />
        <YAxis
          type="category"
          dataKey="name"
          width={Y_WIDTH}
          tick={{ ...axisTick, fill: "#dbe4f0", fontFamily: "var(--font-sans)", fontSize: 12 }}
          stroke={GRID}
          tickLine={false}
        />
        {/* Direct "caught/events" labels on the right (a LabelList on a 0-width segment would vanish). */}
        <YAxis
          yAxisId="label"
          orientation="right"
          type="category"
          dataKey="label"
          width={52}
          tick={axisTick}
          axisLine={false}
          tickLine={false}
        />
        <Tooltip content={<RowTip />} cursor={{ fill: "rgb(147 164 189 / 0.06)" }} />
        <Bar dataKey="caught" stackId="a" fill={fill} stroke={SURFACE} strokeWidth={2} isAnimationActive={false} />
        <Bar dataKey="missed" stackId="a" fill={MISSED_FILL} stroke={SURFACE} strokeWidth={2} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function CaughtChart({ res }: { res: Results }) {
  const headline: Row[] = res.headline.types.map((t) => ({
    name: t.name,
    caught: t.caught,
    missed: t.events - t.caught,
    events: t.events,
    prereg: t.caught_preregistered !== t.caught ? t.caught_preregistered : undefined,
    label: `${t.caught}/${t.events}`,
  }));
  const max = Math.max(...res.headline.types.map((t) => t.events));

  // Post-hoc types: with the new rule off (as the headline ran) and on.
  const posthoc: Row[] = posthocOnlyTypes(res).flatMap((t) => {
    const rows: Row[] = [];
    if (t.caught_rule_off !== undefined) {
      rows.push({
        name: `${t.name} (rule off)`,
        caught: t.caught_rule_off,
        missed: t.events - t.caught_rule_off,
        events: t.events,
        label: `${t.caught_rule_off}/${t.events}`,
        note: "Headline checks, without the same-timestamp rule.",
      });
    }
    rows.push({
      name: `${t.name} (rule on)`,
      caught: t.caught,
      missed: t.events - t.caught,
      events: t.events,
      label: `${t.caught}/${t.events}`,
      note: "With the post-hoc same-timestamp rule.",
    });
    return rows;
  });

  return (
    <div>
      <div className="mb-2 flex flex-wrap gap-x-4 gap-y-1">
        <Swatch colour={CAUGHT_HEX}>Caught (strict)</Swatch>
        <Swatch colour={MISSED_FILL}>Missed</Swatch>
        <Swatch colour={CAUGHT_HEX} kind="hatch">Caught, post-hoc</Swatch>
      </div>
      <Bars rows={headline} max={max} />
      <p className="mt-1 text-[11px] text-ink-500">
        Seeds {res.provenance.headline_seeds.join(", ")}, 24 events per type. Hover a bar for the pre-registered count
        where it differs.
      </p>

      {posthoc.length > 0 && (
        <div className="mt-4 rounded-md border border-dashed border-ink-700 p-3">
          <div className="mb-1 flex flex-wrap items-center gap-2">
            <PostHocBadge />
            <span className="text-xs text-ink-300">
              New attack type and rule, added after the headline results; seeds {res.provenance.posthoc_seeds.join(", ")}.
            </span>
          </div>
          <Bars rows={posthoc} max={max} hatched />
        </div>
      )}
    </div>
  );
}
