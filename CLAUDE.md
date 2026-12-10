# SkyTrust

Personal cybersecurity portfolio project by Inayah (final-year CS Cybersecurity, UOWD).

## What it is
An advisory trust-checking dashboard for airspace traffic. It ingests position reports
(real aircraft from OpenSky over Dubai + simulated drones), checks whether each report is
believable, and labels each aircraft Trusted / Unknown / Suspicious with reasons.
It never controls anything. Not affiliated with any aviation authority.

## Components
1. Data feed (Python): OpenSky collector + drone simulator.
2. Check engine (Python): impossible speed/jump, stale or replayed timestamps,
   duplicate IDs in two places, off filed route, disagreement with an independent
   source (simulated telecom/Remote ID feed). Missing evidence = Unknown, not Suspicious.
3. Attack injector: spoofed position, cloned ID, replayed message.
4. Evaluation: detection rate, false alarms, detection delay per attack type.
5. API (FastAPI) serving statuses and alerts.
6. Dashboard (Lovable or React): live map, alerts, attack lab, results.

## Build order
Week 1 data -> Week 2 check engine -> Week 3 attacks + evaluation ->
Week 4 API + dashboard -> Week 5 deploy, README, demo video.

## Environment
Windows, PowerShell, VS Code, Python venv in .venv.

## Working rules
- I need to understand and explain the check engine in interviews: before writing each
  check, explain the logic and threshold in plain words, then write the code.
- Keep code simple and commented. Small steps; one feature at a time.
- Don't commit data/ or .venv/.