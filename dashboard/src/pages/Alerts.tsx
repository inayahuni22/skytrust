// Alerts. Step 6 adds the episode list with severity and a detail view
// (8-check verdict table + episode timeline).

import { ComingNext, PageHeader, Panel } from "../components/ui";

export function Alerts() {
  return (
    <>
      <PageHeader title="Alerts" sub="Stretches of Suspicious reports on one aircraft. Unknown is never an alert." />
      <Panel title="Severity">
        <ul className="mb-4 space-y-1.5 text-sm text-ink-300">
          <li>
            <span className="mr-2 font-mono text-xs uppercase text-suspicious">High</span>
            an independent source (signal strength or network) flagged it, or two or more checks agree
          </li>
          <li>
            <span className="mr-2 font-mono text-xs uppercase text-warn">Medium</span>
            one self-consistency check alone
          </li>
        </ul>
        <ComingNext step={6}>Episode list per replay, with each check's verdict and reason.</ComingNext>
      </Panel>
    </>
  );
}
