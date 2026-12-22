// Picks the data source at build time from VITE_DATA_SOURCE (default "static").
//   static: precomputed JSON in public/data/ (the deployed Vercel site)
//   api:    the local FastAPI app at VITE_API_URL (adds the live feed)
// Anything else is rejected loudly rather than silently falling back.
// Vite replaces import.meta.env.VITE_DATA_SOURCE with a constant, so a static
// build leaves the API client out of the bundle entirely.

import type { DataSource } from "./source";
import { apiSource } from "./apiSource";
import { staticSource } from "./staticSource";

const wanted = import.meta.env.VITE_DATA_SOURCE ?? "static";

function unknownSource(): never {
  throw new Error(`VITE_DATA_SOURCE="${wanted}" is not a data source (use "static" or "api")`);
}

export const dataSource: DataSource =
  wanted === "static" ? staticSource : wanted === "api" ? apiSource : unknownSource();
