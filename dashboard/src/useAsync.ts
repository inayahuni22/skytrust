// Tiny loader hook: runs an async function and tracks loading / error / data.
// `retry()` runs it again (the data sources drop a failed fetch from their
// cache, so a retry really asks the network again).

import { useEffect, useState } from "react";

export type AsyncState<T> =
  | { status: "loading" }
  | { status: "error"; error: string }
  | { status: "ready"; data: T };

export type AsyncResult<T> = AsyncState<T> & { retry: () => void };

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[] = []): AsyncResult<T> {
  const [state, setState] = useState<AsyncState<T>>({ status: "loading" });
  const [attempt, setAttempt] = useState(0); // bumped by retry()
  useEffect(() => {
    let live = true; // ignore results that arrive after the page changed
    setState({ status: "loading" });
    fn().then(
      (data) => live && setState({ status: "ready", data }),
      (e: unknown) => live && setState({ status: "error", error: e instanceof Error ? e.message : String(e) }),
    );
    return () => {
      live = false;
    };
  }, [...deps, attempt]); // callers pass the values fn depends on
  return { ...state, retry: () => setAttempt((n) => n + 1) };
}
