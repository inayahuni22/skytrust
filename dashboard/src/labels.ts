// Display styling for labels the Python combiner already decided.
// Text comes from map.json; this file only maps each label to a colour.

import type { Label, Report } from "./data/types";

export const LABEL_STYLE: Record<Label, { dot: string; text: string; ring: string }> = {
  trusted: { dot: "bg-trusted", text: "text-trusted", ring: "ring-trusted/30" },
  trusted_consistent: { dot: "bg-consistent", text: "text-consistent", ring: "ring-consistent/30" },
  unknown: { dot: "bg-unknown", text: "text-unknown", ring: "ring-unknown/30" },
  suspicious: { dot: "bg-suspicious", text: "text-suspicious", ring: "ring-suspicious/30" },
};

/** The same colours as hex, for Leaflet layers (keep in step with index.css @theme). */
export const LABEL_HEX: Record<Label, string> = {
  trusted: "#34d399",
  trusted_consistent: "#2dd4bf",
  unknown: "#f59e0b",
  suspicious: "#f43f5e",
};

/** How many reports carry each label (a plain tally of labels Python already set). */
export function labelCounts(reports: Report[]): Record<Label, number> {
  const n: Record<Label, number> = { trusted: 0, trusted_consistent: 0, unknown: 0, suspicious: 0 };
  for (const r of reports) n[r.label] += 1;
  return n;
}

/** Fallback text if map.json hasn't loaded yet. */
export const LABEL_TEXT: Record<Label, string> = {
  trusted: "Trusted",
  trusted_consistent: "Trusted (consistent)",
  unknown: "Unknown",
  suspicious: "Suspicious",
};
