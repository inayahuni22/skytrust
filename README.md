# SkyTrust

**Can you trust where an aircraft says it is?** SkyTrust is an advisory dashboard
that checks whether airspace position reports are believable. It reads position
reports from real aircraft over Dubai and from simulated drones. Each report goes
through eight explainable rule-based checks (impossible jumps, replayed timestamps,
one ID in two places, leaving the filed route, signal strength that doesn't fit,
disagreement with an independent network fix, and more). Every aircraft gets a label
of **Trusted**, **Unknown** or **Suspicious**, with the reasons. Missing evidence
means Unknown, never Suspicious. The checks were evaluated against six drone attack
types from my own attack injector. Thresholds were frozen and predictions were
committed before any attack was run. SkyTrust never controls anything.

**Live demo:** [skytrust-lemon.vercel.app](https://skytrust-lemon.vercel.app)
(static site, opens instantly, no backend)

![SkyTrust Live map: simulated drones over Dubai labelled Trusted, with no-fly zones, receivers and an injected clone attack about to start](docs/screenshot.png)

> Personal cybersecurity portfolio project (final-year Computer Science, Cybersecurity,
> University of Wollongong in Dubai). Advisory only. Simulated data unless stated otherwise.

---

## Contents

- [The problem](#the-problem)
- [How it works](#how-it-works)
- [How it was evaluated](#how-it-was-evaluated)
- [Results](#results)
- [Misses and limitations](#misses-and-limitations)
- [What the public dataset taught me](#what-the-public-dataset-taught-me)
- [Run it](#run-it)
- [Data sources, licences and citations](#data-sources-licences-and-citations)
- [Future work](#future-work)

---

## The problem

Aircraft broadcast their position over **ADS-B**, and drones broadcast theirs
over **Remote ID**. Both are open radio broadcasts **without authentication**.
Anyone with a cheap software-defined radio can listen, and anyone with a
transmitter can send messages that look real. A receiver has no built-in way to
tell an honest message from a forged one.

**Threat model.** SkyTrust considers three kinds of attacker:

| Attacker | What they do | Attacks simulated |
|---|---|---|
| **Rogue operator** | Lies about their own drone in its broadcasts | position jump, slow drift (velocity faked to match), slow drift (position only) |
| **External transmitter** | A second radio on the ground sends messages under someone else's ID | cloned ID, replayed messages (old or re-stamped) |
| **GPS spoofer** | Fools the drone's own GPS, so the drone honestly reports a wrong position | in-flight GPS spoof (slow drag) |

**What SkyTrust does:** for every report, it asks whether the report is
physically and logically believable and whether independent evidence agrees.
**What it does not do:** command or block anything, authenticate messages,
detect jamming, or claim certainty. It is a second opinion for a human.

---

## How it works

```
position reports ──► 8 checks (each: OK / Unknown / Suspicious + reason) ──► combiner ──► one label per aircraft ──► API / dashboard
 (ADS-B, simulated     movement · dynamics · kinematics · route                                (FastAPI locally,
  drones, injector)    timestamp · duplicate-ID · signal strength · network                    static JSON on Vercel)
```

### The eight checks

Each check uses one plain-language rule, and its thresholds come from physics or honest data (see below).

| Check | Question it asks | Flags when (drones / aircraft) |
|---|---|---|
| **Movement** | Could it get here from its last position in time? | implied speed > 25 m/s + 15 m noise / 350 m/s + 300 m; stays flagged 60 s |
| **Dynamics** | Is the change in speed or heading physically possible? | > 6 m/s² velocity change / > 5 m/s² or > 6°/s turn |
| **Kinematics** | Do the reported velocity and heading match how the positions actually move? | speed off by > 32% or heading by > 16° / > 9% or > 5°, 2 windows in a row |
| **Route** | Is it inside its filed corridor? | > 40 m sideways or > 35 m vertical, 3 reports in a row (no flight plans for aircraft: Unknown) |
| **Timestamp** | Is the message stale, from the future, out of order, or an exact replay? | age > 2 s / 450 s; time going backwards; repeated content; 2 failures within 30 s |
| **Duplicate ID** | Is one ID in two places no single aircraft could join? | two alternating tracks out of each other's reach |
| **Signal strength (RSS)** *(independent)* | Does the received signal fit the claimed distance to our receiver? | step of > 9.0 dB / 5.5 dB from its own recent level, 2 in a row |
| **Network position** *(independent)* | Does the mobile network's fix of the drone's modem agree? | > 190 m apart, 3 reports in a row (no feed for aircraft: Unknown) |

Two of these, signal strength and network position, are **independent**: they don't come from the
sender's own claims, so a liar can't simply make them agree.

### The verdict combiner

| Label | Rule |
|---|---|
| **Suspicious** | any check says Suspicious |
| **Trusted** | none Suspicious, ≥ 2 checks OK, and at least one is an independent source |
| **Trusted (consistent, not independently verified)** | none Suspicious, ≥ 2 checks OK, but no independent source |
| **Unknown** | otherwise (not enough evidence), or no report for 60 s |

The dashboard never decides a label. Every label and reason comes from the Python engine.

---

## How it was evaluated

The method matters more than the numbers, so it was fixed in advance:

1. **Thresholds from honest data only.** Limits come from physics or from honest
   traffic: the dataset's legitimate rows, and simulator runs with seeds below
   1000. Attack rows were only looked at to judge whether a check *could* work at
   all, never to set a number.
2. **Split-half.** Honest aircraft and drones were split by ID into halves A and B (seed 7).
   Tolerances = 99.9th percentile on half A × 1.5, rounded up. False alarms
   were then measured on half B, which was never used to derive anything.
3. **Frozen thresholds.** Every threshold was written into a table and committed
   (`56947df`) before any attack evaluation. Any later change is labelled
   *post-hoc* and needs fresh seeds to count.
4. **Pre-registered predictions.** For each attack type I predicted the
   catch rate, which checks would and wouldn't catch it, the delay, and the
   misses, then committed that (`9145ac3`) before the first attack run.
   The results are scored against it, including where I was wrong.
5. **Fresh attack seeds.** Attack runs use seeds ≥ 1000 only (headline: 1101-1103;
   post-hoc test: 1201-1203). Ground truth is joined only after the checks have run.
6. **Strict counting.** An event is *caught* only if a **falsified** message is
   labelled Suspicious. My pre-registered definition also counted a flag on the
   honest report just after the attack ended. I found that flaw and report the
   stricter count as the headline.

Full working, every case and every threshold: [NOTES.md](NOTES.md).

---

## Results

**Drone attacks, pre-registered runs** (3 seeds, 64 drones each, 60 min, 144 attack events):

| Attack | Caught | Predicted | Median delay | Main checks |
|---|---|---|---|---|
| Position jump (100-2,000 m) | **24/24** | 23-24 ✔ | 1 s | movement, route, kinematics, network |
| Slow drift, velocity faked to match | **22/24** | 18-23 ✔ | 41 s | route, network |
| Slow drift, position only | **21/24** | 18-23 ✔ | 47 s | route, network |
| Cloned ID (second transmitter) | **24/24** | 24 ✔ | 2 s | duplicate-ID, movement |
| Replay (old or re-stamped) | **23/24** | 24 ✘ | 2 s | timestamp |
| In-flight GPS spoof | **11/24** | 5-11 ✔ | 148 s | network |
| *Post-hoc:* replay with copied timestamps | *24/24* (10/24 without the fix) | n/a | 3.3 s | timestamp |

**False alarms**

| Data | Suspicious on honest messages |
|---|---|
| Drones, pre-registered runs | **0 of 217,092** (0 on the 48 never-attacked drones) |
| Drones, post-hoc runs | 2 of 249,189 (RSS, single reports just over tolerance) |
| Real aircraft, held-out half B (127 aircraft) | 26 reports on 4 aircraft, all RSS, all low, slow and close to the receiver, where the free-space signal model breaks |

**Real aircraft (public dataset, first five checks):** path modification 15/60,
velocity drift 82/117, ghost aircraft 22/22. The ghost score is inflated: the
dataset's ghosts jump about 10 km per report, which is easy to catch.

The dashboard's **Results** page shows all of this with delay distributions,
predicted vs actual, a type × check table and every missed event. The
**Attack lab** replays ten scenarios, picked by a fixed rule rather than by hand,
including two misses.

---

## Misses and limitations

I report the misses because they show where rule-based checking runs out:

- **GPS spoof: 13 of 24 missed**, all dragged under 200 m. The drone's reports
  stay on route and self-consistent, so only the network fix can see it, and the
  network is coarse (190 m tolerance).
- **Slow drift: 5 missed**, all with final offsets of 55-187 m. That is too small to leave the
  route corridor sideways (or the drift runs along the route), and under the network tolerance.
- **Replay: 1 missed.** Every copy carried exactly a live message's timestamp, so
  every check took it for a harmless re-send. The fix (a "same timestamp, different
  position" rule) is **post-hoc**. It caught 24/24 on fresh seeds but is reported separately.
- **Which side is real?** When an attack ends, the real track "jumps back", and the
  checks flag the honest aircraft too. A recovery step was built and tested as
  pre-registered. It wrongly cleared 29 attack reports, so **it stays off**:
  wrongly clearing an attack is worse than flagging a real aircraft for a while.
- **SkyTrust labels the ID, not the transmitter.** With a cloned ID, the real
  drone is flagged alongside the fake one.
- **Signal strength can be beaten** by an attacker who matches or slowly ramps
  their transmit power. One receiver gives one equation.
- **Route check:** flying the route backwards or skipping legs isn't detected;
  on survey routes the corridor covers most of the area.
- **Simulated world.** The drones, receivers and network feed are simulated
  from stated assumptions (e.g. drone clock error is assumed, not measured), and
  I built both the simulator and the checks. Real aircraft in the live feed have
  no per-receiver signal, flight plan or network fix, so they can at best be
  "Trusted (consistent)".
- **Thin live coverage.** Free ADS-B networks see only about 1-7 aircraft over Dubai at a time.
  The labelled dataset and the simulator carry the evaluation.

---

## What the public dataset taught me

The labelled [ADS-B Message Injection Attacks Dataset](https://doi.org/10.17632/6fhw732ccz.1)
was very useful, and examining it closely turned up three findings:

- **Its attacks are self-consistent.** The generator builds fake positions *from*
  the fake velocity, so attack rows have exactly 0.0° heading error. That is more
  consistent than real traffic (legit 99th percentile: 122°). A kinematic check
  therefore scores near zero on it. That says something about the data, not the check.
- **Its doppler field is synthetic.** Attack rows reuse about 232 values (-186 to +201 Hz)
  unrelated to speed, and legitimate doppler doesn't fit any receiver location. No doppler
  check was built.
- **ML shortcut risk.** A model trained on it would learn the generator, not the
  physics: "too perfect = attack", "|doppler| > 201 Hz = legit", "ghost signal
  sits in a flat -70 to -63 band". It would score well on the dataset and fail on real traffic.
  This is why **ML was dropped from scope** and the rule-based checks were kept as the baseline.

---

## Run it

Prerequisites: Python 3.13, Node 20.19+. Windows/PowerShell commands shown.

### 1. Static dashboard (what the live demo runs)

```powershell
cd dashboard
npm install
npm run dev            # http://localhost:5173
```

It reads the precomputed JSON in `dashboard/public/data/`. No Python needed.

### 2. Local API with a live simulation (and optional attack)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

# terminal 1: API with simulated drones and one injected clone attack
$env:SKYTRUST_LIVE="sim"; $env:SKYTRUST_ATTACK="clone"   # attack is optional
python -m uvicorn skytrust.api.app:app --reload        # http://localhost:8000/api/health

# terminal 2: dashboard against the API
cd dashboard
$env:VITE_DATA_SOURCE="api"; $env:VITE_API_URL="http://localhost:8000"
npm run dev            # open #/live
```

`SKYTRUST_ATTACK` accepts any injector type (`jump`, `drift`, `position_only`,
`clone`, `replay`, `gps_spoof`, `replay_sametime`). Its parameters are random, so it can be missed.

### 3. Local API with real ADS-B over Dubai

```powershell
$env:SKYTRUST_LIVE="adsb"
python -m uvicorn skytrust.api.app:app
```

The API polls adsb.lol every 180 s, capped at 480 requests per day. Run the dashboard as in step 2.

### Tests and reproducing the evaluation

```powershell
python -m pytest
python scripts/download_datasets.py                                   # Mendeley dataset, SHA-256 checked
python scripts/generate_sim_traffic.py --drones 40 --minutes 60 --seed 42 --wind 10   # honest threshold run
python scripts/inject_attacks.py --seed 1101                          # repeat for 1102, 1103
python evaluation/evaluate_attacks.py --seeds 1101,1102,1103
# post-hoc runs (seeds 1201-1203, replay_sametime): commands in NOTES.md
python scripts/export_dashboard.py results; python scripts/export_dashboard.py replays
```

Collected data goes to `data/` (gitignored). On Windows with Smart App Control,
use `python -m pip`, and see [dashboard/README.md](dashboard/README.md) for why the
dashboard pins Vite 7.

### Deploy (Vercel)

Project root `dashboard/`, Vite preset, build `npm run build`, output `dist`.
Leave `VITE_DATA_SOURCE` unset: the static build contains no API client.

### Layout

```
skytrust/checks/   the eight checks          skytrust/combiner.py   verdict combiner
skytrust/sim/      drone simulator, injector  skytrust/api/          FastAPI app (local)
evaluation/        fits, validation, attack evaluation
scripts/           collectors, generators, dashboard export
dashboard/         React + Vite + TypeScript + Tailwind + Leaflet + Recharts
NOTES.md           every decision, threshold and result, with dates
```

---

## Data sources, licences and citations

- **ADS-B Message Injection Attacks Dataset**: H. Ould Slimane, S. Benouadah,
  N. Kaabouch (University of North Dakota). Mendeley Data, V1, 2022.
  DOI [10.17632/6fhw732ccz.1](https://doi.org/10.17632/6fhw732ccz.1).
  Licence **CC BY 4.0**. Used for aircraft thresholds (legitimate rows only) and
  aircraft attack results. Not redistributed here; `scripts/download_datasets.py` fetches it.
  The dataset stays under its own CC BY 4.0 licence; the MIT licence below covers only this
  project's code.
- **OpenSky Network** (second live source; the dataset's legitimate messages also come from it).
  Used under the OpenSky terms of use for research and non-commercial purposes.
  M. Schäfer, M. Strohmeier, V. Lenders, I. Martinovic, M. Wilhelm,
  "Bringing Up OpenSky: A Large-scale ADS-B Sensor Network for Research", IPSN 2014.
- **adsb.lol** (main live source): community ADS-B network, open data under the
  **ODbL**. Data from [adsb.lol](https://www.adsb.lol).
- **Map tiles**: Esri World Dark Gray Canvas. Powered by Esri | Esri, HERE, Garmin,
  © OpenStreetMap contributors, and the GIS user community. The attribution stays
  visible on every map, as Esri's terms require.

Simulated drones, receivers, network fixes and attacks are generated by this project.

**This project's licence:** code is released under the [MIT License](LICENSE), © 2026 Inayah Imran.
Third-party data and tiles above keep their own licences and terms.

---

## Future work

- **Own RTL-SDR receiver in Dubai** (USB SDR + readsb). It would fix two problems at once:
  thin live coverage, and the missing per-message signal strength from a receiver at a known spot,
  so the signal check could run on real aircraft instead of returning Unknown.
- **Multilateration** from several receivers as a stronger independent position. An attacker
  can match one receiver's signal curve, but not several receivers at different spots at once.
- **ML on our own data**: trained on our injector's attacks (with realistic noise) or on fresh
  receiver data, never on the dataset's shortcuts. Compared against these rules on the same
  held-out data, with and without shortcut-prone features.
- Solving "which side is real" with independent evidence, and route progress
  tracking (order and timing of legs).

---

SkyTrust began as my idea at the **NavX Academia Hackathon 2026**, where our team
was **first runner-up in Cyber-Secure Skies**. This repository is a personal project
and is not affiliated with any aviation authority.
