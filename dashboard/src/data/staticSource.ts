// Static source: reads the precomputed JSON in public/data/ (written by
// scripts/export_dashboard.py). This is what the deployed Vercel site uses,
// so the demo works instantly with no backend.

import type { DataSource } from "./source";
import { SCHEMA, type MapLayers, type Replay, type ReplayIndexEntry, type Results } from "./types";

// BASE_URL is "/" unless the site is served from a sub-path.
const DATA_ROOT = `${import.meta.env.BASE_URL}data/`;

// Each file is fetched once per page load; later calls reuse the same promise.
const cache = new Map<string, Promise<unknown>>();

async function fetchJson<T>(path: string): Promise<T> {
  const res = await fetch(DATA_ROOT + path);
  if (!res.ok) throw new Error(`Could not load data/${path} (HTTP ${res.status})`);
  const body = await res.json();
  // Files with a schema number must match the one this dashboard was written for.
  if (body && typeof body === "object" && "schema" in body && body.schema !== SCHEMA) {
    throw new Error(`data/${path} has schema ${body.schema}, dashboard expects ${SCHEMA}`);
  }
  return body as T;
}

function load<T>(path: string): Promise<T> {
  if (!cache.has(path)) {
    const p = fetchJson<T>(path);
    p.catch(() => cache.delete(path)); // allow a retry after a failure
    cache.set(path, p);
  }
  return cache.get(path) as Promise<T>;
}

// Only ids listed in index.json are fetched, so a URL can't request an arbitrary path.
async function replayFile(id: string): Promise<string> {
  const entry = (await load<ReplayIndexEntry[]>("replays/index.json")).find((r) => r.id === id);
  if (!entry) throw new Error(`No replay called "${id}"`);
  return entry.file;
}

export const staticSource: DataSource = {
  kind: "static",
  label: "Static replay",
  getMap: () => load<MapLayers>("map.json"),
  getResults: () => load<Results>("results.json"),
  listReplays: () => load<ReplayIndexEntry[]>("replays/index.json"),
  getReplay: async (id) => load<Replay>(await replayFile(id)),
};
