// About: what SkyTrust is and is not.

import { Legend, PageHeader, Panel } from "../components/ui";

export function About() {
  return (
    <>
      <PageHeader title="About SkyTrust" sub="A cybersecurity portfolio project." />
      <div className="grid max-w-4xl gap-4">
        <Panel title="What it does">
          <p className="text-sm leading-relaxed text-ink-300">
            SkyTrust reads position reports from aircraft and drones, checks whether each report is believable, and
            labels every aircraft with the reasons behind the label. Checks are explainable rules: impossible speed or
            jumps, stale or replayed timestamps, one ID in two places, leaving the filed route, signal strength that
            doesn't fit, and disagreement with an independent network source. Missing evidence means Unknown, not
            Suspicious.
          </p>
          <div className="mt-4">
            <Legend />
          </div>
        </Panel>
        <Panel title="What it is not">
          <ul className="list-disc space-y-1 pl-5 text-sm text-ink-300">
            <li>Advisory only. It never controls or commands anything.</li>
            <li>The traffic shown here is simulated; attacks are injected by our own attack injector.</li>
            <li>Not affiliated with any aviation authority.</li>
          </ul>
        </Panel>
      </div>
    </>
  );
}
