// Results. Step 7 adds Recharts charts, the misses table and the post-hoc
// section. For now: headline numbers and the per-type table from results.json.

import { dataSource } from "../data";
import { useAsync } from "../useAsync";
import { ComingNext, Loaded, PageHeader, Panel, Stat } from "../components/ui";

export function Results() {
  const state = useAsync(() => dataSource.getResults());
  return (
    <>
      <PageHeader
        title="Results"
        sub="Detection rate, false alarms and delay per attack type, on pre-registered seeds."
      />
      <Loaded state={state}>
        {(res) => {
          const h = res.headline;
          const events = h.types.reduce((n, t) => n + t.events, 0);
          const caught = h.types.reduce((n, t) => n + t.caught, 0);
          return (
            <div className="flex flex-col gap-4">
              <div className="grid gap-3 sm:grid-cols-3">
                <Stat label="Attacks caught" value={`${caught}/${events}`} sub={`seeds ${res.provenance.headline_seeds.join(", ")}`} tone="text-accent" />
                <Stat
                  label="False alarms"
                  value={h.false_alarms.suspicious}
                  sub={`of ${h.false_alarms.honest_messages.toLocaleString()} honest messages`}
                  tone={h.false_alarms.suspicious === 0 ? "text-trusted" : "text-warn"}
                />
                <Stat label="Thresholds frozen" value={res.provenance.thresholds_frozen} sub="commit, before any attack run" />
              </div>

              <Panel title="Per attack type (headline)">
                <div className="overflow-x-auto">
                  <table className="w-full text-left font-mono text-xs">
                    <thead className="text-ink-500">
                      <tr className="border-b border-ink-700">
                        <th className="py-2 pr-4 font-normal">Type</th>
                        <th className="py-2 pr-4 text-right font-normal">Caught</th>
                        <th className="py-2 pr-4 text-right font-normal">Median delay</th>
                        <th className="py-2 pr-4 text-right font-normal">Max delay</th>
                        <th className="py-2 font-normal">Prediction</th>
                      </tr>
                    </thead>
                    <tbody>
                      {h.types.map((t) => (
                        <tr key={t.type} className="border-b border-ink-700/50 text-ink-300">
                          <td className="py-2 pr-4 font-sans text-sm text-ink-100">{t.name}</td>
                          <td className="py-2 pr-4 text-right">{t.caught}/{t.events}</td>
                          <td className="py-2 pr-4 text-right">{t.delay_median_s ?? "–"} s</td>
                          <td className="py-2 pr-4 text-right">{t.delay_max_s ?? "–"} s</td>
                          <td className={`py-2 ${t.prediction_held ? "text-trusted" : "text-warn"}`}>
                            {t.prediction_held === undefined ? "–" : t.prediction_held ? "held" : "missed"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Panel>

              <ComingNext step={7}>
                Charts per check, the {res.misses.events.length} missed events with reasons, and the post-hoc
                same-timestamp results shown separately.
              </ComingNext>
            </div>
          );
        }}
      </Loaded>
    </>
  );
}
