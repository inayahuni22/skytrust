# SkyTrust

Personal cybersecurity portfolio project by Inayah (final-year CS Cybersecurity, UOWD).

## What it is
An advisory trust-checking dashboard for airspace traffic. It ingests position reports
(real aircraft over Dubai + simulated drones), checks whether each report is
believable, and labels each aircraft Trusted / Unknown / Suspicious with reasons.
It never controls anything. Not affiliated with any aviation authority.

## Data sources
1. Live ADS-B: a free ADS-B API with better Dubai coverage (adsb.lol, 500 requests/day
   without a key) is the main source; OpenSky is a second source.
   Dubai box: lat 24.7-25.5, lon 54.8-55.8.
   Known limitation: live coverage over Dubai is thin on every free network
   (OpenSky 1-7 aircraft, adsb.lol 4-5 per poll). We stopped searching for a better
   feed; the labelled datasets and simulator carry the evaluation.
2. Labelled attack datasets: the "ADS-B Message Injection Attacks Dataset" (Mendeley,
   DOI 10.17632/6fhw732ccz.1) and UAV GPS spoofing datasets.
3. Simulated drone feed plus our own attack injector.

## Components
1. Data feed (Python): ADS-B + OpenSky collectors, drone simulator.
2. Detection: explainable rule checks: impossible speed/jump, stale or replayed
   timestamps, duplicate IDs in two places, off filed route, disagreement with an
   independent source (simulated telecom/Remote ID feed). Missing evidence = Unknown,
   not Suspicious. A verdict combiner turns them into one label per aircraft.
   (ML is out of scope: see "Future work: ML" in NOTES.md.)
3. Attack injector: spoofed position, cloned ID, replayed message.
4. Evaluation: detection rate, false alarms, detection delay per attack type,
   per check and combined. Thresholds are frozen (NOTES.md) before any attack run.
5. API (FastAPI) serving statuses and alerts.
6. Dashboard (Lovable or React): live map, alerts, attack lab, results.

## Planned layout
- scripts/            data collectors and one-off tools
- skytrust/checks/    rule-based checks
- skytrust/sim/       drone simulator + attack injector
- skytrust/api/       FastAPI app
- evaluation/         evaluation scripts and results
- dashboard/          frontend
- data/               collected/downloaded data (gitignored)

## Build order
Week 1 data -> Week 2 check engine -> Week 3 attacks + evaluation (rules only) ->
Week 4 API + dashboard -> Week 5 deploy, README, demo video.

## Environment
Windows, PowerShell, VS Code, Python venv in .venv.
Project lives at C:\Users\inaya\Projects\skytrust.
Smart App Control blocks pip.exe: always use `python -m pip`, never `pip`.

## Working rules
- I need to understand and explain the check engine in interviews: before writing each
  check, explain the logic and threshold in plain words, then write the code.
- Keep code simple and commented. Small steps; one feature at a time.
- Don't commit data/ or .venv/.
