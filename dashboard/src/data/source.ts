// One interface for "where the data comes from". The pages only talk to this,
// so switching from the static demo to the local FastAPI app (step 9) changes
// no page code.

import type { MapLayers, Replay, ReplayIndexEntry, Results } from "./types";

export type SourceKind = "static" | "api";

export interface DataSource {
  kind: SourceKind;
  /** Short text for the top bar, e.g. "Static replay". */
  label: string;
  getMap(): Promise<MapLayers>;
  getResults(): Promise<Results>;
  listReplays(): Promise<ReplayIndexEntry[]>;
  getReplay(id: string): Promise<Replay>;
}
