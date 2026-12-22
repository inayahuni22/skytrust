// One interface for "where the data comes from". The pages only talk to this,
// so switching from the static demo to the local FastAPI app changes no page code.

import type { Health, LiveFrame, MapLayers, Replay, ReplayIndexEntry, Results } from "./types";

export type SourceKind = "static" | "api";

export interface DataSource {
  kind: SourceKind;
  /** Short text for the top bar, e.g. "Static replay". */
  label: string;
  getMap(): Promise<MapLayers>;
  getResults(): Promise<Results>;
  listReplays(): Promise<ReplayIndexEntry[]>;
  getReplay(id: string): Promise<Replay>;
  /** API only: which live source the server runs. */
  getHealth?(): Promise<Health>;
  /** API only: live reports newer than feed time `since` (null = recent history). */
  getLive?(since: number | null): Promise<LiveFrame>;
}
