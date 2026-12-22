// Live feed polling (api mode only). Asks GET /api/live?since=<now of the last
// answer> every poll_s seconds and keeps the reports of the last history_s
// seconds. Nothing here decides a label: every report arrives labelled by the
// Python check engine; this only collects them.

import { useEffect, useState } from "react";
import type { LiveFrame, Report } from "./data/types";

export interface LiveState {
  frame: Omit<LiveFrame, "reports"> | null; // the latest answer's metadata
  reports: Report[]; // in arrival order, last history_s seconds
  error: string | null; // the latest poll's error; earlier data stays on screen
}

export function useLiveFeed(getLive: (since: number | null) => Promise<LiveFrame>): LiveState {
  const [state, setState] = useState<LiveState>({ frame: null, reports: [], error: null });

  useEffect(() => {
    let stopped = false;
    let timer: number | undefined;
    let since: number | null = null;
    let t0: number | null = null;

    async function tick() {
      let waitS = 2;
      try {
        const f = await getLive(since);
        if (stopped) return;
        waitS = f.poll_s;
        const restarted = t0 !== null && f.t0 !== t0; // the API was restarted: a new feed clock
        t0 = f.t0;
        if (restarted && since !== null) {
          since = null; // ask again for the new feed's recent history
          waitS = 0;
        } else {
          since = f.now;
        }
        const { reports, ...meta } = f;
        setState((prev) => {
          const kept = restarted ? [] : prev.reports.filter((r) => r.t > f.now - f.history_s);
          return { frame: meta, reports: kept.concat(reports), error: null };
        });
      } catch (e) {
        if (stopped) return;
        setState((prev) => ({ ...prev, error: e instanceof Error ? e.message : String(e) }));
      }
      if (!stopped) timer = window.setTimeout(tick, waitS * 1000);
    }

    tick();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [getLive]);

  return state;
}
