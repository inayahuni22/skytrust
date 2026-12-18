// Picks the data source at build time from VITE_DATA_SOURCE (default "static").
// "api" (the local FastAPI app) arrives in Week 4 step 9; until then it is
// rejected loudly rather than silently falling back to static data.

import type { DataSource } from "./source";
import { staticSource } from "./staticSource";

function pickSource(): DataSource {
  const wanted = (import.meta.env.VITE_DATA_SOURCE ?? "static").trim();
  if (wanted === "static") return staticSource;
  throw new Error(
    `VITE_DATA_SOURCE="${wanted}" is not available yet (only "static"; the API source comes in step 9)`,
  );
}

export const dataSource: DataSource = pickSource();
