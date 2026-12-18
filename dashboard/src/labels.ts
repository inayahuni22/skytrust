// Display styling for labels the Python combiner already decided.
// Text comes from map.json; this file only maps each label to a colour.

import type { Label } from "./data/types";

export const LABEL_STYLE: Record<Label, { dot: string; text: string; ring: string }> = {
  trusted: { dot: "bg-trusted", text: "text-trusted", ring: "ring-trusted/30" },
  trusted_consistent: { dot: "bg-consistent", text: "text-consistent", ring: "ring-consistent/30" },
  unknown: { dot: "bg-unknown", text: "text-unknown", ring: "ring-unknown/30" },
  suspicious: { dot: "bg-suspicious", text: "text-suspicious", ring: "ring-suspicious/30" },
};

/** Fallback text if map.json hasn't loaded yet. */
export const LABEL_TEXT: Record<Label, string> = {
  trusted: "Trusted",
  trusted_consistent: "Trusted (consistent)",
  unknown: "Unknown",
  suspicious: "Suspicious",
};
