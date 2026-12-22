// API source: the local FastAPI app (skytrust/api/app.py) at VITE_API_URL.
// Same JSON as the static files, plus /api/health and /api/live for the live
// feed. Local use only: the deployed Vercel site is built with the static source.

import type { DataSource } from "./source";
import { SCHEMA, type Health, type LiveFrame, type MapLayers, type Replay, type ReplayIndexEntry, type Results } from "./types";

const API_ROOT = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/+$/, "");

async function fetchJson<T>(path: string): Promise<T> {
  let res: Response;
  try {
    res = await fetch(API_ROOT + path);
  } catch {
    throw new Error(`Could not reach the SkyTrust API at ${API_ROOT} (is uvicorn running?)`);
  }
  if (!res.ok) {
    // FastAPI puts the reason in "detail" (e.g. "run scripts/export_dashboard.py")
    const detail = await res.json().then((b) => b?.detail, () => undefined);
    throw new Error(`${path}: HTTP ${res.status}${detail ? `, ${detail}` : ""}`);
  }
  const body = await res.json();
  if (body && typeof body === "object" && "schema" in body && body.schema !== SCHEMA) {
    throw new Error(`${path} has schema ${body.schema}, dashboard expects ${SCHEMA}`);
  }
  return body as T;
}

// Exported files don't change while the page is open: fetch each once.
const cache = new Map<string, Promise<unknown>>();
function load<T>(path: string): Promise<T> {
  if (!cache.has(path)) {
    const p = fetchJson<T>(path);
    p.catch(() => cache.delete(path)); // allow a retry after a failure
    cache.set(path, p);
  }
  return cache.get(path) as Promise<T>;
}

export const apiSource: DataSource = {
  kind: "api",
  label: "Local API",
  getMap: () => load<MapLayers>("/api/map"),
  getResults: () => load<Results>("/api/results"),
  listReplays: () => load<ReplayIndexEntry[]>("/api/replays"),
  // The server only serves ids from its index (404 otherwise).
  getReplay: (id) => load<Replay>(`/api/replays/${encodeURIComponent(id)}`),
  getHealth: () => load<Health>("/api/health"),
  // Never cached: every call asks for what is new.
  getLive: (since) => fetchJson<LiveFrame>(since === null ? "/api/live" : `/api/live?since=${since}`),
};
