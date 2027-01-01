// Results: the drone attack evaluation from results.json.
//   - headline numbers;
//   - caught vs missed per type (post-hoc type in its own hatched box);
//   - detection delay dot strips with the predicted delay band;
//   - predicted vs actual (caught ranges and delays);
//   - type x check table;
//   - missed events, one expandable row per type, with the reason no check could see them;
//   - false alarms, post-hoc runs badged.
// Headline numbers come from seeds frozen before any attack run; anything added
// after them (the same-timestamp rule, replay_sametime) is marked post-hoc and
// never mixed into the headline. The page computes nothing but sums for display.

import { dataSource } from "../data";
import { useAsync } from "../useAsync";
import { Loaded, PageHeader, Panel, Stat } from "../components/ui";
import { CaughtChart } from "./results/CaughtChart";
import { DelayStrips } from "./results/DelayStrips";
import { CheckTable, FalseAlarmPanel, MissesTable, PredictionTable } from "./results/Tables";

async function load() {
  const [res, replays] = await Promise.all([dataSource.getResults(), dataSource.listReplays()]);
  return { res, replays };
}

export function Results() {
  const state = useAsync(load);
  return (
    <>
      <PageHeader
        title="Results"
        sub="Detection rate, false alarms and delay per attack type, on pre-registered seeds."
      />
      <Loaded state={state} what="the evaluation results" tall>
        {({ res, replays }) => {
          const h = res.headline;
          const events = h.types.reduce((n, t) => n + t.events, 0);
          const caught = h.types.reduce((n, t) => n + t.caught, 0);
          return (
            <div className="flex flex-col gap-4">
              <div className="grid gap-3 sm:grid-cols-3">
                <Stat
                  label="Attacks caught"
                  value={`${caught}/${events}`}
                  sub={`strict count · seeds ${res.provenance.headline_seeds.join(", ")}`}
                  tone="text-accent"
                />
                <Stat
                  label="False alarms"
                  value={h.false_alarms.suspicious}
                  sub={`of ${h.false_alarms.honest_messages.toLocaleString()} honest messages`}
                />
                <Stat label="Thresholds frozen" value={res.provenance.thresholds_frozen} sub="commit, before any attack run" />
              </div>
              <p className="-mt-1 text-xs text-ink-500">
                Caught: {res.provenance.caught_definition}
              </p>

              <div className="grid gap-4 xl:grid-cols-2">
                <Panel title="Caught vs missed per attack type">
                  <CaughtChart res={res} />
                </Panel>
                <Panel title="Detection delay per type">
                  <DelayStrips res={res} />
                </Panel>
              </div>

              <Panel title="Predicted vs actual">
                <PredictionTable res={res} />
              </Panel>

              <Panel title="Which check caught each type">
                <CheckTable res={res} />
              </Panel>

              <div className="grid gap-4 xl:grid-cols-[3fr_2fr]">
                <Panel title={`Missed events (${res.misses.events.length})`} className="min-w-0">
                  <MissesTable res={res} replays={replays} />
                </Panel>
                <Panel title="False alarms">
                  <FalseAlarmPanel res={res} />
                </Panel>
              </div>
            </div>
          );
        }}
      </Loaded>
    </>
  );
}
