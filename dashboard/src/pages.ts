// The dashboard's pages. Switching is hash-based (#/lab, #/results ...) so a
// refresh or a shared link keeps the page, and static hosting needs no rewrites.

export type PageId = "live" | "lab" | "alerts" | "results" | "about";

export const PAGES: { id: PageId; title: string; hint: string }[] = [
  { id: "live", title: "Live map", hint: "Traffic and trust labels" },
  { id: "lab", title: "Attack lab", hint: "Replay injected attacks" },
  { id: "alerts", title: "Alerts", hint: "Suspicious episodes" },
  { id: "results", title: "Results", hint: "Detection evaluation" },
  { id: "about", title: "About", hint: "What SkyTrust is" },
];

export function pageFromHash(hash: string): PageId {
  const id = hash.replace(/^#\/?/, "");
  return PAGES.some((p) => p.id === id) ? (id as PageId) : "live";
}
