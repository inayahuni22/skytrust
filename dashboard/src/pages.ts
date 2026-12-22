// The dashboard's pages. Switching is hash-based (#/lab, #/results ...) so a
// refresh or a shared link keeps the page, and static hosting needs no rewrites.
// A page can take one sub-part: #/lab/<scenario> opens that Attack lab replay.

export type PageId = "live" | "lab" | "alerts" | "results" | "about";

export const PAGES: { id: PageId; title: string; hint: string }[] = [
  { id: "live", title: "Live map", hint: "Traffic and trust labels" },
  { id: "lab", title: "Attack lab", hint: "Replay injected attacks" },
  { id: "alerts", title: "Alerts", hint: "Suspicious episodes" },
  { id: "results", title: "Results", hint: "Detection evaluation" },
  { id: "about", title: "About", hint: "What SkyTrust is" },
];

/** "#/lab/jump" -> ["lab", "jump"] */
function hashParts(hash: string): string[] {
  return hash.replace(/^#\/?/, "").split("/");
}

export function pageFromHash(hash: string): PageId {
  const id = hashParts(hash)[0];
  return PAGES.some((p) => p.id === id) ? (id as PageId) : "live";
}

/** The part after the page, e.g. the scenario in "#/lab/jump"; "" if none. */
export function subFromHash(hash: string): string {
  const raw = hashParts(hash)[1] ?? "";
  try {
    return decodeURIComponent(raw);
  } catch {
    return raw; // a malformed link (e.g. "%E0") shouldn't crash the page
  }
}
