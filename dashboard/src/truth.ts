// Display styling for the evaluation's ground-truth tags (`truth` on a report,
// added by the export after the checks ran). SkyTrust never sees these: they
// only colour the Alerts timeline and split the Attack lab's two transmitters.
// Keep the hex values in step with index.css @theme.

import type { Episode, ReportTruth } from "./data/types";

export const TRUTH_HEX: Record<ReportTruth, string> = {
  injected: "#a78bfa", // violet: a message the attacker sent
  after_attack: "#60a5fa", // blue: the real aircraft after its attack ended
  honest: "#64748b", // grey: the real aircraft
};

export const TRUTH_TEXT: Record<ReportTruth, string> = {
  injected: "Attack (injected message)",
  after_attack: "Real track after the attack",
  honest: "Real aircraft",
};

type EpisodeTruth = NonNullable<Episode["truth"]>;

export const EPISODE_TRUTH_TEXT: Record<EpisodeTruth, string> = {
  attack: "attack",
  after_attack: "after attack",
  false_alarm: "false alarm",
};

export const EPISODE_TRUTH_HEX: Record<EpisodeTruth, string> = {
  attack: TRUTH_HEX.injected,
  after_attack: TRUTH_HEX.after_attack,
  false_alarm: "#94a3b8",
};

/** Not caught: neutral slate, so amber only ever means Unknown. */
export const MISSED_HEX = "#94a3b8";
