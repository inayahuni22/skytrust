// Live map. Step 4 draws the real map (zones, receivers, routes, dots, trails)
// and loops the clean replay. For now: the map layers and a label count of the
// clean replay, which proves the static data loads end to end.

import { dataSource } from "../data";
import type { Label, MapLayers, Replay } from "../data/types";
import { useAsync } from "../useAsync";
import { ComingNext, Legend, Loaded, PageHeader, Panel, Stat } from "../components/ui";
import { LABEL_STYLE } from "../labels";

async function loadLive(): Promise<{ map: MapLayers; clean: Replay }> {
  const [map, clean] = await Promise.all([dataSource.getMap(), dataSource.getReplay("clean")]);
  return { map, clean };
}

export function LiveMap() {
  const state = useAsync(loadLive);
  return (
    <>
      <PageHeader title="Live map" sub="Drone traffic over Dubai, each report labelled by the check engine." />
      <Loaded state={state}>
        {({ map, clean }) => {
          // Count the labels Python assigned (display only, nothing is re-decided).
          const counts: Record<Label, number> = { trusted: 0, trusted_consistent: 0, unknown: 0, suspicious: 0 };
          for (const r of clean.reports) counts[r.label] += 1;
          return (
            <div className="grid gap-4 xl:grid-cols-[1fr_300px]">
              <Panel title="Airspace · Dubai" right={<Legend labels={map.labels} />}>
                <div className="grid-bg flex aspect-[16/9] min-h-64 flex-col items-center justify-center gap-3 rounded-md border border-ink-700 bg-ink-950 p-6 text-center">
                  <div className="font-mono text-xs text-ink-500">
                    lat {map.bbox.lat[0]}–{map.bbox.lat[1]} · lon {map.bbox.lon[0]}–{map.bbox.lon[1]}
                  </div>
                  <ComingNext step={4}>
                    Map with no-fly zones, receivers, filed routes and coloured aircraft. It will loop the clean replay.
                  </ComingNext>
                </div>
              </Panel>

              <div className="flex flex-col gap-4">
                <Stat label="Aircraft" value={clean.aircraft.length} sub={`${clean.duration_s} s clean replay`} />
                <Stat label="Reports checked" value={clean.reports.length.toLocaleString()} sub={`${map.checks.length} checks per report`} />
                <Panel title="Labels in this replay">
                  <ul className="space-y-1.5 text-sm">
                    {(Object.keys(counts) as Label[]).map((l) => (
                      <li key={l} className="flex items-center justify-between">
                        <span className="flex items-center gap-2 text-ink-300">
                          <span className={`h-2 w-2 rounded-full ${LABEL_STYLE[l].dot}`} />
                          {map.labels[l]}
                        </span>
                        <span className={`font-mono ${LABEL_STYLE[l].text}`}>{counts[l]}</span>
                      </li>
                    ))}
                  </ul>
                </Panel>
                <Panel title="Map layers">
                  <ul className="space-y-1 text-sm text-ink-300">
                    <li>{map.receivers.length} receivers ({map.receivers.map((r) => r.id).join(", ")})</li>
                    <li>No-fly zones: {map.no_fly_zones.map((z) => `${z.name} ${z.radius_m / 1000} km`).join(", ")}</li>
                  </ul>
                </Panel>
              </div>
            </div>
          );
        }}
      </Loaded>
    </>
  );
}
