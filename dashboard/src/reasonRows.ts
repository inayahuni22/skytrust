// Compact, fixed-shape version of a check's reason for the Attack lab panel.
// Display only: the verdict letter (O/U/S) and the reason come from Python
// unchanged. This file picks a fixed short phrase per kind of reason and copies
// the numbers out of the text, so the panel can keep them in fixed columns.
// It never computes a number. A reason it doesn't recognise gets a generic
// phrase; the full Python text is always available in the panel.

import type { CheckName } from "./data/types";

export interface ReasonRow {
  phrase: string; // fixed wording, no numbers
  value: string; // main number, e.g. "289 m"
  note: string; // second number, e.g. "4 in a row"
}

/** One kind of reason: if `when` matches, use `phrase` and copy the numbers `value` / `note` capture. */
interface Pattern {
  when: RegExp;
  phrase: string;
  value?: RegExp;
  note?: [RegExp, (n: string) => string];
}

const IN_A_ROW: Pattern["note"] = [/(\d+) (?:reports|windows) in a row/, (n) => `${n} in a row`];
const AGO: Pattern["note"] = [/\((\d+) s ago\)/, (n) => `${n} s ago`];

const PATTERNS: Partial<Record<CheckName, Pattern[]>> = {
  movement: [
    { when: /^jumped/, phrase: "jumped, still on the new track", value: /jumped ([\d.]+ km)/, note: AGO },
    {
      when: /^moved/,
      phrase: "moved impossibly fast",
      value: /\((\d+ m\/s)\)/,
      note: [/limit is (\d+ m\/s)/, (n) => `limit ${n}`],
    },
  ],
  dynamics: [
    {
      when: /^heading turned/,
      phrase: "turned impossibly fast",
      value: /\(([\d.]+ deg\/s)\)/,
      note: [/limit is (\d+) deg/, (n) => `limit ${n}`],
    },
    {
      when: /changed/,
      phrase: "velocity changed impossibly fast",
      value: /\(([\d.]+ m\/s2)\)/,
      note: [/limit is (\d+) m/, (n) => `limit ${n}`],
    },
  ],
  kinematics: [
    {
      when: /positions imply/,
      phrase: "reported motion doesn't match track",
      value: /positions imply (\d+ m\/s)/,
      note: [/reported speed is (\d+ m\/s)/, (n) => `said ${n}`],
    },
    { when: /positions move towards/, phrase: "reported motion doesn't match track", value: /\((\d+ deg) apart/, note: IN_A_ROW },
  ],
  rss: [{ when: /^signal [\d.]+ dB/, phrase: "signal unlike its usual level", value: /^signal ([\d.]+ dB)/, note: IN_A_ROW }],
  route: [
    { when: /from filed route/, phrase: "off its filed route", value: /([\d.]+ m) from filed route/, note: IN_A_ROW },
    { when: /the filed altitude/, phrase: "off its filed altitude", value: /(\d+ m) (?:above|below)/, note: IN_A_ROW },
  ],
  network: [
    {
      when: /where the network locates|from the network fix/,
      phrase: "not where the network locates it",
      value: /(\d+ m) from/,
      note: IN_A_ROW,
    },
  ],
  timestamp: [
    { when: /^exact copy/, phrase: "exact copy of an earlier message", note: AGO },
    {
      when: /^same timestamp/,
      phrase: "same timestamp, different place",
      value: /but (\d+ m) away/,
      note: [/\((\d+) such messages/, (n) => `${n} messages`],
    },
  ],
  duplicate_id: [
    {
      when: /^two tracks/,
      phrase: "two tracks active under one ID",
      value: /two tracks ([\d.]+ km)/,
      note: [/\((\d+ and \d+) messages/, (n) => `${n.replace(" and ", "+")} msgs`],
    },
    { when: /^a second position/, phrase: "second position under this ID", value: /([\d.]+ km) away/ },
  ],
};

/** `verdict` is the check's letter in Report.v; `reason` its Python text. */
export function reasonRow(check: CheckName, verdict: string, reason = ""): ReasonRow {
  if (verdict === "O") return { phrase: "OK on this report", value: "", note: "" };
  const waiting = /waiting/.test(reason);
  // An Unknown verdict that isn't "waiting for confirmation" means missing evidence.
  if (verdict !== "S" && !waiting) return { phrase: "can't judge this report", value: "", note: "" };
  const p = PATTERNS[check]?.find((x) => x.when.test(reason.replace(/^.*waiting for confirmation: /, "")));
  const value = (p?.value && reason.match(p.value)?.[1]) ?? "";
  const n = p?.note && reason.match(p.note[0])?.[1];
  return {
    phrase: waiting ? "waiting for confirmation" : (p?.phrase ?? "flagged (see full reason)"),
    value: value.replace("m/s2", "m/s²"),
    note: n ? p!.note![1](n) : "",
  };
}
