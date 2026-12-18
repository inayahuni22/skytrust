// Attack lab. Step 5 adds the picker with playback (play/pause, 1x/4x/16x,
// scrubber with attack start/end/caught markers). For now: the replay list.

import { dataSource } from "../data";
import type { Outcome } from "../data/types";
import { useAsync } from "../useAsync";
import { ComingNext, Loaded, PageHeader, Panel } from "../components/ui";

const OUTCOME_STYLE: Record<Outcome, string> = {
  clean: "border-trusted/40 text-trusted",
  caught: "border-accent/40 text-accent",
  missed: "border-warn/40 text-warn",
};

export function AttackLab() {
  const state = useAsync(() => dataSource.listReplays());
  return (
    <>
      <PageHeader
        title="Attack lab"
        sub="Recorded runs with one injected attack each. Thresholds were frozen before any attack ran."
      />
      <div className="mb-4">
        <ComingNext step={5}>Pick a replay and play it on the map, with markers for attack start, end and first catch.</ComingNext>
      </div>
      <Loaded state={state}>
        {(replays) => (
          <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
            {replays.map((r) => (
              <Panel key={r.id}>
                <div className="flex items-start justify-between gap-3">
                  <h3 className="text-sm font-medium text-ink-100">{r.title}</h3>
                  <span className={`shrink-0 rounded border px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider ${OUTCOME_STYLE[r.outcome]}`}>
                    {r.outcome}
                  </span>
                </div>
                <p className="mt-2 text-xs leading-relaxed text-ink-300">{r.summary}</p>
                <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11px] text-ink-500">
                  <span>{r.attack_id ?? "no attack"}</span>
                  <span>{r.duration_s} s</span>
                  <span>{r.drones} drones</span>
                  {r.delay_s !== null && <span className="text-ink-300">caught after {r.delay_s} s</span>}
                  {r.posthoc && <span className="text-warn">post-hoc rule</span>}
                </div>
              </Panel>
            ))}
          </div>
        )}
      </Loaded>
    </>
  );
}
