// Small display formatters shared by the pages.

/** "HH:MM:SS" in UTC for a unix time in seconds. */
export function utc(unixS: number): string {
  return new Date(unixS * 1000).toISOString().slice(11, 19);
}

/** "MM:SS" for a duration in seconds. */
export function mmss(s: number): string {
  const m = Math.floor(s / 60);
  return `${String(m).padStart(2, "0")}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
}
