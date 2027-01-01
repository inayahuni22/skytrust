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

## Week 4 plan: API + dashboard (agreed 2026-12-18)
Constraint: the deployed demo works instantly and free, no sleeping backend. So the
deployed site is STATIC (precomputed JSON); FastAPI is for local use only.

Decisions:
- Hosting: Vercel. Frontend: React + Vite + TypeScript in dashboard/, react-leaflet
  (Esri World Dark Gray tiles, keyless), Tailwind, Recharts. Dark control-room style from the hackathon
  prototype, SkyTrust branding only (no "dans"), top-bar tags "Simulated data" /
  "Advisory only" plus the active source.
- The frontend never decides a label; every label/reason comes from Python.
- JSON format: skytrust/serialize.py (shared by the export script and the API).
  Exports go to dashboard/public/data/ (committed; root /data/ stays ignored):
  results.json, map.json, replays/index.json, replays/<id>.json.
- Alert episodes are DISPLAY ONLY: a stretch of Suspicious reports on one ID,
  ended by a gap > 10 s. Not the combiner's recovery episodes (recovery stays off).
- Severity (display only): high = rss/network flagged or 2+ checks; medium = one
  self-consistency check. Unknown is never an alert.
- 10 replays, chosen by fixed rule: clean; for jump, drift, position_only, clone,
  replay, gps_spoof the strictly caught headline event (seeds 1101-1103) whose delay
  is closest to its type's median; replay_sametime the same way from seeds
  1201-1203 (marked post-hoc); gps_spoof_missed and position_only_missed = the
  largest missed drag/offset. Combiner runs on the FULL run (checks keep state),
  then a window (attack start - 90 s to end + 90 s) is cut; victim + 9 nearest clean
  drones. Export asserts each replay's outcome matches the evaluation CSV.
  Size test: every JSON file < 1 MB.
- Source switch: build-time env VITE_DATA_SOURCE=static|api (default static),
  VITE_API_URL for api. One DataSource interface, staticSource + apiSource.
- API (local): GET /api/health, /api/replays, /api/replays/{id}, /api/results, /api/map,
  /api/live?since=t (same report shape). SKYTRUST_LIVE=sim|adsb; adsb polls
  adsb.lol every 180 s (<= 480 requests/day). Dashboard polls every 2 s.

Build order (one commit per step):
1. [done] serialize.py + results.json export (scripts/export_dashboard.py results) + tests
2. [done] replay export (scripts/export_dashboard.py replays): selection rule, window,
       episodes, truth tags, map.json, size test. Picked: jump s1101 A001, drift s1101
       A010, position_only s1102 A022, clone s1101 A029, replay s1103 A036, gps_spoof
       s1103 A043, replay_sametime s1201 A050, misses s1103 A024 + s1101 A044.
       Files 260-590 KB raw, 18-36 KB gzipped.
3. [done] dashboard scaffold (Vite/TS/Tailwind, layout, staticSource); deploy to Vercel early.
       Hash routes #/live #/lab #/alerts #/results #/about; pages show real data with
       "Step N" placeholders. Vercel: root dashboard/, Vite preset, npm run build, dist.
4. [done] map: zones, receivers, routes, coloured dots, trails, hover; Live map loops the clean replay.
       Basemap: keyless Esri World Dark Gray (decided 2026-12-18). No CARTO, no map key:
       CARTO raster tiles need a key since 25 Sep 2026. Esri's attribution must stay visible.
5. [done] playback + Attack lab: picker, play/pause, 1x/4x/16x, scrubber with start/end/caught markers.
       Scenario in the URL (#/lab/<id>). Missed replays show "Not caught" + outcome.why. Clone/replay
       victims draw as two dots (real drone + second transmitter), split by the truth tag (display only).
       Label colours: Trusted green, Trusted (consistent) teal, Unknown amber, Suspicious red.
6. [done] Alerts: episode list with severity (HIGH solid white, MEDIUM grey outline: red is only for Suspicious; filter); detail =
       8-check verdict table for one report (onset by default, pick any on the timeline) + checks x time
       timeline with a ground-truth band (violet injected, grey real aircraft, blue real track after attack).
       URL #/alerts/<replay>:<n>. Also: Attack lab "Ground truth" toggle (on by default) for the two-dot
       split; "not caught" is slate (#94a3b8), so amber only ever means Unknown.
7. [done] Results page (Recharts 3): caught/missed stacked bars (post-hoc type in its own hatched box,
       rule off vs on), delay dot strips (symlog axis, median tick, predicted band), predicted vs actual,
       type x check table, misses table, false alarms (post-hoc badged). Caught = cyan, missed fill
       #64748b. Amber only means Unknown: "Simulated data" and warnings ("wrong") use neutral ink;
       the warn token is gone. Alerts: clone/replay episodes note that SkyTrust labels the ID, not
       the transmitter.
8. [done] FastAPI (skytrust/api/app.py): health, results, map, replays, replays/{id}. Serves the
       exported files via serialize.read_export (schema-checked; EXPORT_DIR shared with the export
       script), read per request. Replay ids only from the index (404 otherwise); 503 if the export
       is missing. CORS for the Vite dev server. Run: python -m uvicorn skytrust.api.app:app --reload
9. [done] live sources (skytrust/live.py), GET /api/live?since=t, apiSource + VITE_DATA_SOURCE switch.
       sim: 10 drones, seed 2001 (SKYTRUST_SEED), 1 h played in real time from the first /api/live
       request, 300 s warm-up run at once. SKYTRUST_ATTACK=<type> injects one attack 60 s after feed
       start, 300 s long, params drawn from the injector's ranges (can be missed). adsb: background
       poll every 180 s from the first request, hard cap 480/day (UTC), shared client skytrust/adsb.py.
       Frame = report_entry shape (no truth) + aircraft, active (server decides who went quiet), routes,
       attack, status. /api/health adds "live". Top bar: "Local API · Live simulation + clone attack";
       adsb mode tag "Live map: real ADS-B". Static build tree-shakes the API client out (0 refs).
10. [done] polish: shared LoadingState / ErrorState (Retry) / EmptyState / Notice in components/ui.tsx (neutral
       ink, never amber/red); useAsync gains retry(); ErrorBoundary per page (keyed by page); unknown #/lab/<id> and
       #/alerts/<id> links say so; malformed hash no longer throws; index.html first-paint + noscript.
       Root README.md for recruiters/reviewers (demo link + screenshot are TODO placeholders).
Tester fixes (2026-12-30, display only): legends count reports per label and dim zeros; attacked drone = white
       dashed square (not cyan, which read as teal); Attack lab panel has one fixed row per ever-flagged check
       (src/reasonRows.ts copies numbers out of the Python reason), 1 Hz while playing, full reason on hover/pause.
       Results "Missed events" = one collapsed row per type (ranges, reason, size-vs-tolerance bar), events on expand;
       the bar reads each type's "tolerance" from results.json, exported from network.TOLERANCE_M (frozen), never typed in.

## Environment
Windows, PowerShell, VS Code, Python venv in .venv.
Project lives at C:\Users\inaya\Projects\skytrust.
Smart App Control blocks pip.exe: always use `python -m pip`, never `pip`.
It also blocks unsigned native Node binaries: the dashboard uses Vite 7 (not 8: Rolldown
is blocked and its WASI fallback can't resolve C:\ paths) with rollup overridden to
@rollup/wasm-node in dashboard/package.json. Don't upgrade to Vite 8 or drop the override.

## Working rules
- I need to understand and explain the check engine in interviews: before writing each
  check, explain the logic and threshold in plain words, then write the code.
- Keep code simple and commented. Small steps; one feature at a time.
- Don't commit data/ or .venv/.
- Never add Co-Authored-By or any other AI attribution lines (e.g. "Generated with
  Claude Code") to commit messages or PR descriptions.
- Commit hashes are cited as provenance (NOTES.md, scripts/export_dashboard.py,
  evaluation/evaluate_attacks.py, exported JSON). History was rewritten on 2026-12-22
  to drop attribution trailers: thresholds frozen = 56947df (was 35b1c6e), predictions
  committed = 9145ac3 (was d2630f3). Old history is on branch backup/pre-trailer-strip.
