// Shared pieces for the Results page charts: colours, axis styling, tooltip box.
// Every number on the Results page comes from results.json; these files only draw it.

import type { ReactNode } from "react";

import type { Results, TypeRow } from "../../data/types";

/** Caught: the accent cyan, as in the Attack lab. */
export const CAUGHT_HEX = "#22d3ee";
/** Missed, as a chart fill: a darker slate than the "not caught" text (#94a3b8),
 *  so it stays clearly apart from cyan (validated: normal-vision ΔE 26.6). */
export const MISSED_FILL = "#64748b";
/** Check flagged Suspicious (the type x check table is shaded in this hue). */
export const SUSPICIOUS_RGB = "244 63 94";

export const SURFACE = "#0b1220"; // panel background (ink-900), used for 2px gaps
export const GRID = "#1c2a40"; // ink-700
export const AXIS_TEXT = "#93a4bd"; // ink-300
export const MUTED_TEXT = "#4b5d78"; // ink-500
export const PRIMARY_TEXT = "#dbe4f0"; // ink-100

export const axisTick = { fill: AXIS_TEXT, fontSize: 11, fontFamily: "var(--font-mono)" };

/** Attack types that exist only in the post-hoc run (not in the headline). */
export function posthocOnlyTypes(res: Results): TypeRow[] {
  const headline = new Set(res.headline.types.map((t) => t.type));
  return res.posthoc.types.filter((t) => !headline.has(t.type));
}

/** Dark tooltip box used by every chart (Recharts `content`). Values lead, labels follow. */
export function TipBox({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="max-w-xs rounded-md border border-ink-700 bg-ink-900 px-2.5 py-2 text-[11px] leading-relaxed shadow-xl shadow-black/50">
      <div className="mb-0.5 text-ink-300">{title}</div>
      <div className="font-mono text-ink-100">{children}</div>
    </div>
  );
}

/** SVG hatch used to mark post-hoc data (rule added after the headline results). */
export function HatchDefs({ id, colour }: { id: string; colour: string }) {
  return (
    <defs>
      <pattern id={id} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
        <rect width="6" height="6" fill={colour} fillOpacity={0.25} />
        <line x1="0" y1="0" x2="0" y2="6" stroke={colour} strokeWidth="3" />
      </pattern>
    </defs>
  );
}

/** Legend swatch: filled, outlined or hatched rectangle + text. */
export function Swatch({ colour, kind = "fill", children }: {
  colour: string;
  kind?: "fill" | "hatch" | "ring";
  children: ReactNode;
}) {
  const style =
    kind === "fill"
      ? { background: colour }
      : kind === "ring"
        ? { border: `1.5px solid ${colour}`, borderRadius: 999 }
        : { backgroundImage: `repeating-linear-gradient(45deg, ${colour} 0 2px, ${colour}40 2px 4px)` };
  return (
    <span className="flex items-center gap-1.5 text-[11px] text-ink-300">
      <span className={`inline-block h-2.5 ${kind === "ring" ? "w-2.5" : "w-3.5 rounded-sm"}`} style={style} />
      {children}
    </span>
  );
}
