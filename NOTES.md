# SkyTrust notes

## EVALUATION SUMMARY (detection work closed 2026-12-15)

Rule-based checks only (no ML: see "Future work: ML"). Every threshold was
frozen (table: "FROZEN THRESHOLDS") and predictions were committed before any
attack run. Details and every case: sections further down.

**Headline: drone attacks, pre-registered** (seeds 1101-1103, 144 events; an
event is caught when a falsified message is labelled Suspicious):

| attack | caught | median delay | main checks |
|---|---|---|---|
| position jump (100-2,000 m) | **24/24** | 1 s | movement, route, kinematics, network |
| slow drift, velocity faked to match | **22/24** | 41 s | route, network |
| slow drift, position only | **21/24** | 47 s | route, network |
| cloned ID (second transmitter) | **24/24** | 2 s | duplicate-ID, movement |
| replay (old or re-stamped) | **23/24** | 2 s | timestamp |
| in-flight GPS spoof | **11/24** | 148 s | network (independent position) |

**False alarms:** drones 0 of 217,092 honest messages in the headline runs
(0 on the 48 clean drones). Post-hoc runs: 2 of 249,189 (rss, single reports
just over tolerance). Aircraft (Mendeley legit half B, held out): 26 reports
on 4 of 127 aircraft, all rss on low, slow aircraft close to the receiver,
where the free-space model breaks.

**Misses and why:**
- **GPS spoof: 13 missed**, all dragged < 200 m before the spoof ended. The
  reports stay on route and self-consistent, so only the network position sees
  it, and the network is coarse (190 m tolerance).
- **Drift / position only: 5 missed**, all with final offsets 55-187 m: too
  small to leave the route corridor sideways (or running along the route), and
  under the network tolerance.
- **Replay: 1 missed**, stamped with exactly a live message's timestamp, so
  every check took it for a re-send. Fixed post-hoc (below).
- Structural: every check also flags the **real** track when an attack ends
  (the jump back). The "which side is real" recovery step was tested as
  pre-registered and **stays off**: it wrongly cleared 29 attack rows from small
  jumps.

**Aircraft (Mendeley dataset, first five checks only; timestamp and
duplicate-ID never run on its attack rows):** path modification 15/60, velocity
drift 82/117, ghost aircraft 22/22. The ghost result is inflated: the dataset's
ghosts jump ~10 km per report. The dataset's attacks are self-consistent, which
hides most path modifications from every motion check.

**What is post-hoc** (chosen after seeing results, reported separately):
- **same-timestamp rule** in the timestamp check. Tested on fresh seeds
  1201-1203: the deliberate same-timestamp replay caught 24/24 (10/24 without
  it), no other outcome changed, no new false alarms;
- **rss near-ground gate** for aircraft: off by default, comparison only;
- the `replay_sametime` attack type, added to test the fix.


Findings worth remembering when designing checks and thresholds.

## Simulated drones: implied vs reported speed (2026-12-11)

Run: 10 drones, 20 min, seed 42, 6,000 reports, one every 2 s per drone.
"Implied speed" = straight-line distance between two consecutive reports of the
same drone / time between them. Compared with the drone's reported velocity:

| | value |
|---|---|
| mean difference (implied - reported) | +0.04 m/s |
| std dev | 1.56 m/s |
| implied **faster** than reported, max | 5.97 m/s |
| implied **faster** than reported, 99th percentile | 3.42 m/s |
| implied **slower** than reported, max | 14.79 m/s |

**Why faster is small:** it comes only from GPS noise (sigma 2 m per position, so
the gap between two positions is off by ~2.8 m per axis; over 2 s that is ~1.5 m/s).
This matches the std dev we measured. Noise can make a drone look a little faster
than it is, never a lot faster.

**Why slower is big (turns):** when a drone passes a waypoint between two reports,
it flies around a corner but we measure the straight line across it. At a sharp
turn (survey line ends, delivery turnaround) the straight line is much shorter
than the path flown, so implied speed drops towards zero while the drone is
still flying at full speed.

**Consequences for the impossible-movement check:**
- Only flag implied speed that is too *high*. Flagging "implied differs from
  reported" in both directions would raise false alarms at every turn.
- For drones, allow ~6 m/s (about 12 m over a 2 s step) on top of the speed limit
  for GPS noise.
- Reported altitude/speed can sit slightly outside the true ranges
  (seen: 21.6-121 m, 4.5-18.1 m/s) because of noise. Checks must not treat that
  as a violation.

**Update (simulator v2):** the first simulator turned *instantly* at waypoints
(a 90 deg corner at 20 m/s = ~14 m/s2), which no multirotor can do and which any
realistic acceleration check would flag. Drones now accelerate at 2.5 m/s2, stop
at corners sharper than 60 deg and slow for gentle ones. Re-measured (seed 42):
implied-reported std 1.59 m/s, faster max 6.67 m/s, slower max 6.09 m/s (turns no
longer produce big drops because drones slow down first). Reported speed change
max 3.0 m/s2; velocity-vector change max 4.76 m/s2. Movement check on the new
output: 0 suspicious.

## Movement check: sticky suspicious verdict (trade-off)

After a jump, the jumped-to position becomes the reference for the next
report. Without memory, an attacker could jump once and then fly smoothly from
the fake position: one flag, then "ok" forever. So a SUSPICIOUS verdict stays on
for 60 s per ID, with the reason "jumped X km at time T, still on the new track".

Costs:
- **A genuine glitch stays visible for 60 s.** One bad GPS fix or MLAT position
  keeps a real aircraft suspicious for a minute, not one report.
- **The check cannot tell which side of a jump is real.** When a spoof ends and
  the real track comes back, that is also a jump, so the *real* aircraft is
  suspicious for the next 60 s. Seen in the dataset: 199 legit rows flagged in the
  mixed stream, all on aircraft under velocity-drift attack: 21 jumps back to the
  real track + 178 sticky follow-ons. Deciding which track is real is the job of
  the independent-source check.
- **It only delays.** An attacker who stays on the fake track longer than 60 s
  looks clean afterwards. Smooth fake tracks are for the route and
  independent-source checks.
- **Row counts get inflated.** One jump becomes ~30 flagged rows at 2 s
  reporting. Evaluation must count detections per attack event (and detection
  delay), not only per row.

60 s is a judgement call: long enough to be noticed on the dashboard, short
enough that a recovered aircraft isn't flagged for long.

**Planned improvement (not built yet): work out which side of the jump is real.**
Remember the track from before the jump (last position, speed, heading). When a
second jump happens inside the sticky window, check whether the new position
continues the pre-jump track, i.e. it lies roughly where the aircraft would be
if it had kept flying as before the first jump. If it does, the return jump
is the real aircraft reappearing:
- clear the sticky flag for the current (real) position, and
- re-label the segment between the two jumps as the anomaly ("positions from
  T1 to T2 were off the real track"), not the real aircraft after T2.
This would remove most of the 199 false flags on legit rows after velocity-drift
attacks, and gives a better story on the dashboard: *the jumped segment* was
fake, not the aircraft. Open questions: how far ahead to extrapolate (the
longer the fake segment, the less certain), and what to do if the aircraft
turned during the fake segment.

## Movement check validation on the Mendeley dataset (2026-12-11)

Script: `evaluation/validate_movement.py`. Aircraft thresholds: 350 m/s + 300 m.

**Legit rows only (label 0):** 11,158 rows, 253 aircraft, 10,852 pairs with a
positive time gap.
- Implied speed: max 321.6 m/s, 99.9th pct 307.5 m/s, 99th pct 276.0 m/s.
- **0 legit pairs flagged.** The threshold leaves ~28 m/s headroom over the
  fastest honest pair. (Max reported velocity: 311.8 m/s.)
- 2,572 legit rows repeat the previous position (stale `lastposupdate`); they are
  treated as repeats, not compared.

**Full stream, thresholds unchanged:**
- Label 1 (path modification): 95 of 2,790 rows flagged (3.4%), from **9 unique
  jumps on 9 of 60 attacked aircraft**, each at the start of the attack. On the
  other 51 aircraft the fake path starts smoothly (bends away at normal speed),
  which this check is not designed to catch. 685 label-1 rows have no position.
- Label 2 (ghost aircraft): 5,511 of 5,579 flagged (98.8%). Not a strong result:
  the dataset's ghost positions scatter ~10 km every 10 s (median implied speed
  ~1,065 m/s). Realistic ghosts with smooth tracks would pass this check.
- Label 3 (velocity drift): 14 of 2,789 flagged; mostly caught when the real
  track resumes (see sticky trade-off above).

## The Mendeley attacks are self-consistent (2026-12-11)

**How attack labels are used:** attack rows (labels 1-3) were looked at only to
judge whether a planned check *can* work at all (feasibility). They were never
used to set or tune a threshold. Thresholds come from physics, legit rows
(label 0), our own collector data and the honest simulator.

Feasibility probe: for consecutive rows of the same aircraft and label, compare
the reported velocity/heading with the speed and direction implied by the
positions.

| per pair | legit | path mod (1) | velocity drift (3) |
|---|---|---|---|
| heading vs direction of movement, median | 0.3 deg | **0.0 deg** | **0.0 deg** |
| same, 99th percentile | 122 deg | **0.0 deg** | **0.0 deg** |
| reported vs implied speed, median | 2.3 m/s | 2.2 m/s | 0.4 m/s |

The dataset's generator builds the fake positions *from* the fake velocity and
heading, so attack rows agree with themselves perfectly; they are *more*
consistent than real traffic. Consequences:
- **A kinematic-consistency check (reported vs implied motion) will catch almost
  none of labels 1 and 3 on this dataset.** It is still worth building for
  real-world position-only spoofing (ADS-B sends position and velocity in
  separate message types) and for our own injector, but its score here will be
  near zero, and that is a finding, not a bug.
- **Velocity drift shows up instead as impossible dynamics**: e.g. reported speed
  141 -> 283 m/s in 10 s (14 m/s2) at 1,900 m altitude, where the fastest legit
  change is 3.5 m/s2. Hence the separate dynamics check.
- **Path modification looks like legit** in acceleration and turn rate too, so
  outside the jump at onset (9 of 60 aircraft) only the route and
  independent-source checks can catch it.

### ML shortcut risk

"Exactly 0.0 deg heading error" is an artifact of how the dataset was made. An
ML model given consistency features (implied-vs-reported error) will learn
"too perfect = attack". That scores well on this dataset and fails on real
traffic, where an attacker's messages carry noise like everyone else's.
Mitigations: report ML results with and without consistency features; also
test on attacks from our own injector (which adds realistic noise); treat a
suspiciously high ML score on this dataset as a warning, not a win.

## Dynamics check (impossible speed/heading changes) (2026-12-11)

Script: `evaluation/validate_dynamics.py`. Thresholds set from physics; legit
rows and the honest simulator only confirm them.

| profile | limit | allowance | honest data max | honest p99.9 |
|---|---|---|---|---|
| aircraft speed change | 5 m/s2 | 2 m/s | 2.72 m/s2 (legit) | 2.05 |
| aircraft turn rate (>= 50 m/s) | 6 deg/s | 3 deg | 4.83 deg/s (legit) | 4.33 |
| drone velocity-vector change | 6 m/s2 | 2 m/s | 4.76 m/s2 (sim v2) | 4.49 |

- **False alarms: 0** on 11,158 legit rows and on 6,000 honest-sim rows.
- **Velocity drift (label 3), per event** (one event = one consecutive run of
  label-3 rows on one aircraft): **69 of 117 events caught (59%)**, 68 of them on
  the first attack row (delay 0 s), 1 after 10 s.
- Missed 48 events. First attack row: 23 had a physically possible change
  (gentle drift onset, which this check cannot see), 11 had no speed/heading,
  5 had a non-increasing time, 1 had a 239 s gap.
- In the mixed stream, 65 legit rows are flagged = **17 events**, all the real
  speed returning when a drift ends (e.g. fake 148 m/s -> real 74 m/s), plus
  stale re-sends of that same report. As with the movement check, the check
  can't tell which side of the change is real.
- 3,440 legit rows are unknown: 2,452 have no speed/heading, 695 are the first
  report or stale repeats of it, the rest are gaps > 60 s.
- Stale velocity: a re-sent identical value is not new evidence; when it
  changes we measure from when the old value was *first* seen (gentlest
  possible rate). A stale suspicious value keeps its verdict while re-sent.

## Kinematic-consistency check (reported vs implied motion) (2026-12-11)

Script: `evaluation/validate_kinematics.py`. 30 s window for aircraft (>= 3
positions, >= 18 s span), 8 s for drones; turning = reported headings spread
> 10 deg (then heading not compared, speed only flagged if implied too high);
2 mismatching windows in a row before SUSPICIOUS.

**On the ground is excluded.** First derivation attempt gave nonsense (p99.9
relative speed error 100%, heading error 175 deg). Cause, from legit rows only:
all 9 legit aircraft with persistent mismatches were `on_ground=True`, with the
velocity field frozen at the last airborne value (e.g. exactly 48.374152 m/s for
minutes while taxiing at LaGuardia). Ground reports now return UNKNOWN.

**Split-half tolerances** (legit aircraft split by ID, seed 7; tolerance =
p99.9 x 1.5 measured on half A, rounded up):

| | measured p99.9 (half A) | tolerance in code |
|---|---|---|
| aircraft speed, slow windows (< 50 m/s) | 3.03 m/s | 5 m/s |
| aircraft speed, relative | 5.7% | 9% |
| aircraft heading (straight, >= 50 m/s) | 3.2 deg | 5 deg |
| drone speed, relative (sim half A) | 21% | 32% |
| drone heading (sim half A) | 9.0 deg | 14 deg (15 since sim v3, see below) |

Drone speed tolerance is loose because the window averages over speed-up and
braking phases; the sim has no windows under 3 m/s, so the drone 2 m/s floor
is the physics default, not measured.

**False alarms: 0** on legit half B (127 aircraft, never used to derive), 0 on
half A, 0 on sim half B.

**Attacks, per event, tolerances unchanged:**
- Path modification: **6 of 60 (10%)**, all at the onset jump, all already
  caught by the movement check. Adds nothing new on this dataset, as expected.
- Velocity drift: **51 of 117 (44%)**, higher than the "near zero" predicted.
  47 of the 51 are flagged within 40 s of the start: the window mixes real and
  fake reports, and the reported speed jumps before the positions catch up.
  So it catches the *transition*, not the self-consistent middle of the attack.
  Only 4 are later (50-240 s).
- In the mixed stream, 150 legit rows are flagged, all on attacked aircraft
  (the transition back when an attack ends).

**Three checks together, per event:**

| | events | movement | dynamics | kinematics | kinematics-only | any |
|---|---|---|---|---|---|---|
| path modification | 60 | 9 | 11 | 6 | 0 | **13 (22%)** |
| velocity drift | 117 | 3 | 69 | 51 | 7 | **77 (66%)** |

All three checks catch attack *boundaries* (onset and end), not the smooth
middle. 47 of 60 path modifications remain undetected by any rule so far.

## Decision: "which side is real" belongs in the verdict-combining layer (2026-12-12)

All three checks (movement, dynamics, kinematics) flag the **real** track when an
attack ends: the return from fake to real is itself a jump / impossible change /
mismatch window. Seen in the mixed stream: 199 (movement), 65 (dynamics) and 150
(kinematics) legit rows flagged, all on attacked aircraft after an attack.

So the fix is **built once, in the layer that combines verdicts**, not three
times inside each check:
- Each check keeps reporting what it sees ("a discontinuity at time T").
- The combining layer keeps the pre-attack track (last position, speed, heading)
  per ID. When a second discontinuity arrives inside the window, it asks whether
  the new state continues the pre-attack track. If yes, the segment between the
  two discontinuities is re-labelled as the anomaly and the current (real)
  state is cleared.
- One implementation means one threshold to justify, one set of tests, and the
  checks stay simple and independent.
- The independent-source check (RSS) is the strongest evidence for this: the
  real aircraft's signal returns to its own baseline when the attack ends.

The "Planned improvement" under the movement check's sticky verdict is
superseded by this.

## Independent-source probe: rss and doppler (2026-12-12)

Scripts: `evaluation/probes/probe1_ranges.py` ... `probe4_baselines.py` (exploratory,
not checks). Receiver fit and all tolerances use legit rows (label 0) only; attack
rows were only looked at for feasibility.

**What the dataset documents:** nothing about rss/doppler beyond their names. No
units, no receiver location, no statement whether they were measured or
generated. `Receiver messages.csv` is 270 raw messages with the same columns
minus rss, doppler and label; no receiver position either.

**Receiver location, fitted from rss:** grid search for the point where rss
best follows log10(distance). Full legit set: 40.70 N, 73.45 W (Long Island),
corr -0.91. Half A of legit aircraft alone: 40.69 N, 73.43 W (~2 km away), so
the fit is stable. Aircraft are 4-77 km from it, median 49 km.

**rss is physical.** Units undocumented: a dB scale, legit -90 to -61, so dBm
or dBFS. Fit on half A: `rss = -17.54 * log10(distance_m) - 2.8`, close to the
free-space -20 dB per decade. Bad values exist (aircraft a32a35 at +82.16 dB).
- Across aircraft, residuals are heavy-tailed: half-A p99.9 14.8 dB, half B
  max 28.5 dB. Transponder power differs per aircraft (median offset std 2.2 dB,
  up to +8.7 dB). A single global curve is too loose to be a useful check.
- Within one aircraft, rss is smooth: consecutive-report step p99 1.1-1.5 dB.
  Shift vs the aircraft's own last 60 s: p99 3.2 dB, p99.9 10.2 dB, max 21.2.
- Within a track whose distance changes by >= 0.15 decade (~41%), the slope of
  rss vs log10(distance) is p10/p50/p90 -25.3 / -18.6 / -9.1 (87 legit tracks).

**Feasibility on attacks (no tuning):**

| | what rss shows |
|---|---|
| path modification (1) | nothing: median residual 0.4 dB, shift 0.1 dB. The generator kept the real aircraft's rss, and physically a 5 km offset at 50 km changes expected rss by only ~0.8 dB, below noise. |
| ghost aircraft (2) | rss sits in a flat band (-70.5 to -63.6) whatever the claimed distance: within-track slope -0.8 vs legit -18.6. |
| velocity drift (3) | median jump of 15.2 dB vs the aircraft's own last 60 s at onset: a different transmitter. |

**Caveat, ghost results will be inflated.** A track check (does rss follow
distance?) is sound physics: the same transmitter cannot keep a constant signal
while its distance changes by 40%. But the dataset's ghosts were generated with
rss drawn from a narrow flat band, which is the easiest possible case. A real
attacker with one transmitter at a fixed spot also gives a near-constant rss
(their distance to our receiver doesn't change), so the idea carries over, but
an attacker who ramps transmit power to fake the expected curve would pass. Any
ghost catch rate from this dataset is an upper bound, not a real-world estimate.

**doppler is not usable here.** Size fits Hz at 1090 MHz (1 m/s closing speed =
3.64 Hz; legit max 1,150 Hz ~ 316 m/s), but:
- legit doppler vs predicted radial velocity: corr <= 0.10 for any receiver
  location in a 4.5 x 6 deg grid;
- 21% of legit rows exceed the physical maximum v/lambda;
- on straight steady flight it jumps a median 98 Hz between 10 s reports;
- attack rows: always -186 to +201, drawn from ~232 values reused across all
  attacks, unrelated to speed. Synthetic.
No relationship can be fitted from legit rows, so no doppler check is built.
(Possibly it includes the receiver's oscillator offset; either way, unusable.)

**ML shortcut risk, more of it:** |doppler| > 201 means certainly legit, and
ghost rss sits in a narrow -70 to -63 band. A model given raw rss/doppler will
learn the generator, not the physics. Report ML results with and without them.

**Real world:** our live feeds are aggregated across receivers, so there is no
per-receiver rss tied to a known location. For live aircraft this check
returns UNKNOWN ("no receiver measurement"). Simulator and injector will
generate rss from a fixed simulated receiver using the fitted curve, per-aircraft
offset and noise above; injected attacks transmit from the attacker's location.

## Future work

- **Own RTL-SDR receiver in Dubai** (USB SDR + dump1090/readsb). Fixes two things
  at once: thin live coverage (we'd see everything in line of sight, not what
  sparse volunteer feeders upload) and missing real signal data (per-message
  rss from a receiver at a known location, so the independent-source check
  runs on live traffic instead of returning UNKNOWN).
- Multilateration from several receivers as a stronger independent position:
  one receiver's rss curve can be matched by an attacker controlling transmit
  power; several receivers at different spots cannot easily be matched at once.

## RSS check: receiver fit and split-half tolerances (2026-12-12)

Script: `evaluation/fit_receiver_rss.py`. Legit rows only, halves split by ID
(seed 7, the same halves as the kinematics check, via `common.split_ids`).

**Usable rows:** airborne, position + altitude present, rss valid (-100 to
-20 dB), position at most 15 s old, rss not an exact repeat. The probes had
compared fresh rss against stale positions (legit p90 position age 133 s); with
stale positions removed, the step-shift tail drops from p99.9 10.2 dB (probe 4)
to 4.4 dB (half A). Half A: 3,081 usable rows, 110 aircraft; half B: 3,392, 120.

**Receiver and curve:**

| | receiver | corr | slope dB/decade | intercept |
|---|---|---|---|---|
| half A (used) | 40.672 N, 73.398 W | -0.924 | -17.13 | -4.36 |
| half B (own fit) | 40.705 N, 73.432 W | -0.902 | -18.60 | +1.88 |

B's receiver lands 4.7 km from A's. A's curve on B: residual median -0.37 dB.

**Step tolerance (half A):** single-report |shift| p99.9 4.37 dB; 2-in-a-row
statistic p99.9 3.44, max 5.96 -> **5.5 dB**. On half B: 16 of 3,005 reports
over, on **4 aircraft**, max 17.1 dB. All four are slow (30-70 m/s), below 600 m
and 2-17 km from the receiver (approach/departure near it): rss ramps smoothly
20-28 dB over 60-90 s while the free-space curve predicts little change. Ground
reflections and the antenna pattern at low elevation angles break the free-space
model there. A's 110 aircraft happened to contain milder cases. This is a
real limit of a single-receiver free-space model, not noise.

**Track threshold (half A):** 858 testable windows on only 37 aircraft (heavily
overlapping). Window slopes p0.1 -38.0, p50 -18.3, p99.9 +13.9, max +19.8.
Deviation p99.9 31.1 x 1.5 -> flag only if slope > **+29.9 dB/decade**: above 0,
so a flat ghost (slope ~ -0.8) would pass. Over a 0.15-decade distance change,
rss noise of a few dB already swings the slope by tens of dB/decade. Recorded,
not tuned: with this window the track sub-check cannot separate a flat signal
from honest traffic. (Half B: 1 of 831 windows above it, slope 38.0.)

## RSS check (step test, option a) (2026-12-15)

Check: `skytrust/checks/rss.py`; validation: `evaluation/validate_rss.py`.
Design chosen: **5.5 dB step, 2 reports in a row, baseline frozen up to 300 s,
no track sub-check.** Per aircraft: residual = measured rss - curve at the claimed
distance; baseline = median of its own residuals over the last 60 s (>= 3
reports); flag a shift > 5.5 dB on 2 reports in a row in the same direction.
When a shift starts, the baseline is frozen at its pre-shift value so a sustained
attack doesn't become its own baseline after 60 s; the freeze ends when the
signal returns, or after 300 s (the new level is then accepted, same trade-off
as the movement check's sticky window). The track sub-check was dropped: its
threshold came out above 0 dB/decade (see the fit section above).

### Main result (near-ground gate off, the default)

**False alarms on legit half B (never used to derive): 26 rows = 6 flagged
stretches on 4 of 127 aircraft.** All four are the low, slow aircraft near the
receiver already seen in the fit (91-556 m, 3-16 km, ~50 m/s, shifts 8-21 dB).
Half A (reference): 6 rows on 1 aircraft (acb10a, 2,842 m, 9 km, +7.4 dB). It's
from the half the tolerance was derived on but still flagged, because the
check's statistic (frozen baseline, excludes over-tolerance reports) is not
exactly the fit's.

**Attacks, per event, constants unchanged:**

| | events | caught | delay median | delay max |
|---|---|---|---|---|
| path modification | 60 | 5 (8%) | 10 s | 280 s |
| ghost aircraft | 22 | 21 (95%) | 320 s | 1,780 s |
| velocity drift | 117 | 52 (44%) | 10 s | 620 s |

Mixed stream: 119 legit rows flagged, 87 on attacked aircraft (the signal
returning to its own level when an attack ends: same "which side is real"
problem as the other checks), the other 32 are the half A/B cases above.

Ghost: the 95% is **not** a real-world estimate. The dataset's ghosts have rss
in a flat band while their positions scatter ~10 km per report, so the residual
jumps. They take a median 320 s to catch and the movement check already catches
all 22. A ghost from a real transmitter with a smooth track has its own level
as its baseline and would pass.

### Four checks together, per event (gate off)

| | events | movement | dynamics | kinematics | rss | **rss-only** | any of 3 | any of 4 |
|---|---|---|---|---|---|---|---|---|
| path modification | 60 | 9 | 11 | 6 | 5 | **3** | 13 | 16 |
| ghost aircraft | 22 | 22 | 22 | 22 | 21 | **0** | 22 | 22 |
| velocity drift | 117 | 3 | 69 | 51 | 52 | **5** | 77 | 82 |

What only rss catches (inspected one by one):
- **Velocity drift, 5 events, real.** All at cruise altitude (8.5-13.5 km),
  11-83 km from the receiver, flagged 10-20 s after onset with shifts of 9-19 dB,
  and they stay flagged for most of the attack (e.g. 25 of 26 rows). The fake
  velocity was physically possible and self-consistent, so the motion checks
  saw nothing, but the signal came from a different transmitter. This is the
  kind of attack the independent source exists for.
- **Path modification, 1 clear (a060ae):** 9,197 m, flagged 10 s in, 8 of 9 rows.
- **Path modification, 1 plausible (899104):** flagged 280 s in, 4.3 km from the
  receiver. Close in, a few km of fake offset does change the expected rss by
  several dB (unlike at 50 km), so this may be real physics.
- **Path modification, 1 doubtful (a1452b):** 282 m, 14.5 km from the receiver,
  inside the low-and-close zone where honest aircraft also get flagged. Don't
  count it as a detection.

So honestly: rss adds **5 velocity-drift events and 1-2 path modifications** on
this dataset. Overall: path modification 13 -> 14-15 of 60, velocity drift
77 -> 82 of 117.

### Post-hoc rule, chosen after seeing half B: near-ground gate

`near_ground_gate=True`: UNKNOWN when altitude < 1,000 m AND ground range to
the receiver < 20 km. **The rule and its numbers were chosen after seeing half
B's false alarms, so half B is no longer an independent test of it.** Recorded
for comparison; off by default.

| | gate off (main) | gate on (post-hoc) |
|---|---|---|
| half B false alarms | 26 rows, 4 aircraft | **0** |
| half A false alarms | 6 rows, 1 aircraft | 6 rows, 1 aircraft |
| half B rows judged OK (coverage) | 2,970 | 2,662 (-10%) |
| path modification events | 5 | 5 |
| ghost events | 21 | 17 |
| velocity drift events | 52 | 50 |
| legit rows flagged, mixed stream | 119 | 87 |

To use it as a real result it would need fresh legit data (e.g. our own
receiver).

### Limitation: transmit power

The check notices a *change* in signal level relative to the aircraft's own
recent level. An attacker who controls their transmit power can beat it:
- **Match the level at the start.** If the injected messages arrive at the same
  strength as the real aircraft's (possible with one receiver at a known spot),
  there is no step. The dataset's path-modification generator did exactly this
  by accident (kept the real rss), hence only 5 of 60.
- **Ramp slowly.** The 60 s median follows a gradual change. Tested
  (`test_gradual_power_ramp_passes`): 1 dB per 10 s report (6 dB/min, 24 dB in
  4 min) stays ~3.5 dB above the median and is never flagged; 2 dB per report is
  caught.
- **Ghosts** have no honest baseline: a new ID's first level is its baseline.
- **Wait 300 s.** After the freeze expires the new level is accepted.
One receiver gives one equation; power is a free variable to the attacker.
Several receivers at different spots (multilateration / rss ratios) remove
that freedom: see Future work.

## Simulator v3: wind gusts and imperfect path-following (2026-12-15)

Before v3, drones flew exactly along their route lines (only 2 m GPS noise on
reports), so any corridor width would show 0 false alarms and prove nothing.
v3 adds, kept simple:
- **Gusts:** a disturbance velocity per axis that wanders around 0 (std dev
  10% of the wind speed, ~5 s long; vertical 30% of horizontal). The off-path
  drift grows from it and the autopilot pulls back over ~3 s, so drift is
  smooth. One wind speed per run, random 2-10 m/s or `--wind`.
- **Corner cutting:** at gentle corners the drone switches to the next leg up
  to 10 m early, having braked to the corner speed. Sharp corners (where it
  stops) are flown to the point.
- Reported velocity includes the drift.

**First attempt was unphysical, and the dynamics check caught it:** gusts at 20%
of wind speed lasting 3 s, and cutting sharp corners at speed, gave 236 honest
reports over the 6 m/s2 drone limit (max 10.4 m/s2). A controlled multirotor
resists most of a gust, and missions that stop at sharp corners don't cut
them. Fixed as above. (Same lesson as v2's instant turns.)

**Re-validated on v3** (40 drones, 60 min, seed 42, wind 10 m/s = the windiest
the simulator allows):
- dynamics: 0 false alarms; vector change max 5.61, p99.9 4.69 m/s2 (v2: 4.76).
- kinematics: 0 false alarms on sim half B. Re-running the derivation rule on
  v3 half A gives rel 0.315 (code 0.32) and heading 14.2 deg (code was 14).
  **Heading bumped to 15 deg** to follow the rule; re-validated: 0 false alarms
  on legit half B and sim half B, attack results unchanged (aircraft only).
- route: see below.

## Route check (drones) (2026-12-15)

Check: `skytrust/checks/route.py`; validation: `evaluation/validate_route.py`;
tests: `tests/test_route.py`.

**Logic:** each filed route carries a **declared corridor** (the operator's
operational volume), default **30 m sideways, 20 m vertical** from an error
budget (GNSS error, gust drift, autopilot corner rounding, margin). The check
enforces corridor + **GPS allowance (10 m / 15 m = 5 x GNSS std dev 2 m / 3 m)**
on the reported position: sideways = shortest distance to the route line (any
leg), vertical = distance from the route altitude there. **3 reports in a row
outside** (6 s) -> SUSPICIOUS. No route_id, route not on file, or a route filed
by another ID -> UNKNOWN; missing altitude -> sideways only.

**Split-half on honest drones (v3, wind 10 m/s), by drone ID:**

| | half A p99.9 | x 1.5 | half A max | half B max | limit |
|---|---|---|---|---|---|
| sideways | 11.0 m | 16.5 m | 14.8 m | 13.1 m | 40 m |
| vertical | 10.0 m | 15.0 m | 12.6 m | 13.2 m | 35 m |

**False alarms on held-out half B: 0 of 36,000 reports** (20 drones). The
default has more than 2x headroom over the windiest honest drone. Sideways
p99.9 by pattern: delivery 9.8, inspection 11.5, survey 10.0 m.

**Detection:** no drone attacks yet (the drift-off-route attack comes with the
Week 3 injector). Covered by unit tests: a gradual bend off the route (flagged
on the 3rd report outside), wobbling inside the corridor, cut/overshot corners
(ok), cutting an L-shaped corner diagonally (flagged), a single glitch (not
flagged), vertical departure, missing route (unknown).

**Limitations:**
- **Flying the route backwards or skipping legs isn't detected:** the check
  measures distance to the whole route line and ignores order and timing
  (tested in `test_backwards_or_skipped_legs_not_detected`). Fixing it needs
  progress tracking along the route and a filed schedule.
- **Survey routes:** lines are 80 m apart, so the corridor covers most of the
  survey area. There the check means "inside the area", and a fake position
  on another line of the same survey passes.
- **Own-GPS spoofing:** the autopilot follows the spoofed position, so the
  reports stay on the route while the real drone drifts off. Needs an
  independent position source (Remote ID / telecom).
- **Only as strict as what was declared:** an operator who files a huge
  corridor makes the check weak.
- **Aircraft:** no flight plans in our data, so UNKNOWN for all aircraft.

## Verdict combiner, basic (2026-12-15)

Code: `skytrust/combiner.py`; evaluation: `evaluation/validate_combined.py`;
tests: `tests/test_combiner.py`. All five checks run on every report.

| label | rule |
|---|---|
| Suspicious | any check SUSPICIOUS |
| Trusted | none suspicious, >= 2 checks OK, and an **independent source** among them (rss; the simulated Remote ID feed once it exists) |
| Trusted (consistent, not independently verified) | none suspicious, >= 2 checks OK, no independent source OK |
| Unknown | otherwise |

Per aircraft: the latest report's label; no report for 60 s -> Unknown ("lost
contact"). No extra hold: the checks keep their own. Route is not independent
(it compares the sender's own claim with a filing).

**False alarms, held-out halves:**

| | gate off (main) | gate on (post-hoc) |
|---|---|---|
| legit half B (127 aircraft) | 26 rows, 6 stretches, **4 aircraft** (all rss) | **0** |
| legit half A (reference) | 6 rows, 1 aircraft (rss) | 6 rows, 1 aircraft |
| sim half B (20 drones) | **0** of 36,000 | n/a (no rss in sim) |

The RSS low-altitude cases carry straight through: every combined false alarm
on legit data comes from the rss check; movement, dynamics, kinematics and
route add none.

**Label spread, legit half B (gate off):** Trusted 2,970 (52%), Consistent
1,040 (18%), Unknown 1,708 (30%), Suspicious 26. Gate on moves 308 rows from
Trusted to Consistent. Sim drones: 99.9% Consistent (no independent source
in the sim yet), 20 Unknown (first reports).

**Attacks, full stream, per event (gate off; gate on in brackets where different):**

| | events | movement | dynamics | kinematics | rss | route | **combined** | delay median / max |
|---|---|---|---|---|---|---|---|---|
| path modification | 60 | 9 | 11 | 6 | 5 | 0 | **16 (27%)** [15] | 0 / 280 s |
| ghost aircraft | 22 | 22 | 22 | 22 | 21 [17] | 0 | **22 (100%)** | 10 / 20 s |
| velocity drift | 117 | 3 | 69 | 51 | 52 [50] | 0 | **82 (70%)** | 0 / 20 s |

Route is 0 because the dataset has no filed routes (Unknown for all aircraft).
The 16th path modification is a1452b, the doubtful low-and-close rss catch
(see the RSS section), and it disappears with the gate on. Realistic reading:
**15 of 60**. Ghost 100% is inflated (dataset ghosts scatter ~10 km per report).

**Mixed stream:** 371 legit rows flagged (gate on: 345), **339 on attacked
aircraft** (the real track after an attack ends, all checks together), 32 on
others (gate on: 6). The 339 are the target for the "which side is real" step.

## Which side is real (recovery step): built, measured, OFF by default (2026-12-15)

Code: `skytrust/recovery.py` + `Combiner(recovery=True)`; tolerances:
`evaluation/fit_recovery.py`; evaluation: `evaluation/validate_combined.py`
(step 2+3); tests: `tests/test_recovery.py`.

**Design (agreed before coding):** when an aircraft turns suspicious at T1, an
episode opens with the last non-suspicious report as the anchor (not updated
while open). A later report closes it only if **every available test passes**:
position within tolerance of the anchor projected in a straight line, speed
within tolerance, rss residual within 5.5 dB of the anchor's baseline. On close,
an episode record says "reports T1-T2 were not this aircraft", and only
**movement, dynamics, kinematics** flags are set aside; **RSS and route flags are
never discounted**. Past decisions are not rewritten.

**Tolerances, legit half A / honest-sim half A** (straight-line projection error
and speed change, p99.9 x 1.5 per time gap). Cap rule fixed before any attack
result: expire at 300 s or when the position tolerance exceeds 5 km.

| gap | aircraft position / speed | drone position / speed |
|---|---|---|
| 0-10 s | 500 m / 25 m/s | 145 m / 25 m/s |
| 10-30 s | 2,800 m / 34 m/s | 880 m / 27 m/s |
| 30-60 s | ~~8,500 m~~ (over 5 km) | 2,340 m / 26 m/s |
| 60-120 s | ~~26,600 m~~ | 4,555 m / 26 m/s |
| 120-300 s | ~~101,100 m~~ | ~~10,750 m~~ |
| **cap** | **30 s** | **120 s** |

These aircraft turn a lot (New York approaches): straight-line projection is
off by p99.9 5.6 km after 30-60 s. Half B: 99.955% of honest aircraft pairs
within 30 s pass (4 fail), drones 100%. The 0-10 s group was added before any
attack result, so short gaps get a tighter tolerance than 10-30 s.

**Two bugs found by the evaluation, fixed (rule and numbers unchanged):**
1. A stale (re-sent) position was treated as "still on track" without the
   speed/signal tests. Dataset velocity-drift rows often re-send an old position
   with a new fake velocity. Now a stale position is no evidence (fails).
2. The cap was measured on position time, which stands still on stale
   positions, so recovery ran for minutes. Now measured on receive time.
With the bugs: 66 attack rows wrongly cleared, 34 real rows cleared. All 34 were
bug artefacts.

**Result, full stream (gate off; gate on identical for these lines):**
- **Attack rows wrongly cleared: 12.**
- **Attack events lost: 0.**
- Real-track rows on attacked aircraft cleared: **0 of 339**.
- Episodes: 14 closed, 135 expired.

Every wrongly cleared row: anchor -> cleared row, distance from projection,
discounted flag:

| aircraft | attack | after anchor | off projection | set aside |
|---|---|---|---|---|
| a059e3 | path modification | 20 s | 502 m | dynamics |
| a365f8 | velocity drift | 20 s | 416 m | kinematics |
| a365f8 | velocity drift | 10 s | 103 m | kinematics |
| a20120 | velocity drift | 20 s | 64 m | kinematics |
| a2f710 | velocity drift | 12 s | 1,251 m | kinematics |
| a24720 | velocity drift | 11 s | 1,288 m | kinematics |
| a07dc8 | path modification | 25 s | 231 m | dynamics |
| a389eb | velocity drift | 29 s | 160 m | movement |
| a389eb | velocity drift | 22 s | 267 m | movement |
| a389eb | velocity drift | 10 s | 5 m | movement |
| a38285 | velocity drift | 15 s | 1,053 m | movement |
| a13ff1 | velocity drift | 14 s | 392 m | kinematics |

**Why:** in its first 10-30 s an attack hasn't moved away from the real track
yet (the generator starts the fake from the real position), so its reports pass
the "continues the anchor track" test. The flag that caught it was about
*velocity* (kinematics/dynamics) or a small jump, and that flag is exactly what
got set aside. **Being on the pre-attack track does not prove a report is real
when the attack is in the velocity fields.** And it can't help either: every
real return here comes after the 30 s aircraft cap, so it clears nothing real.

**Decision:** `Combiner(recovery=False)` is the default. Wrongly clearing an
attack is worse than a real aircraft staying flagged. The 339 real-track rows
stay flagged; the "which side is real" problem is open. Drones (120 s cap) may
behave differently, but there are no drone attacks until the Week 3 injector.

**Limitation: poisoned anchor.** The anchor is the last report before the first
*flag*, not before the attack started. An attack that starts gently (below every
check's threshold) and is flagged only later has a fake anchor. A "return" to it
would clear fake reports while the real aircraft stays flagged. Nothing in the
design can detect this from one aircraft's own reports; only an independent
source (rss baseline from before the attack, Remote ID) could.

## PRE-REGISTRATION: recovery rule to test on drones in Week 3 (written 2026-12-15)

Written before the drone attack injector or any drone attack data exists.
**Not run on the Mendeley dataset, and it won't be.** Recovery stays OFF by
default until this test says otherwise.

**Rule to test ("seen off the track first"):** an open episode may close only if,
earlier in the same episode, at least one report was **seen off the anchor
track**: a report with a newer position than the anchor (dt > 0), inside the
cap, whose position is more than the position tolerance from the anchor's
projected track. Reports that fail only on speed or signal, or that have a
stale or missing position, do not count as "seen off". Rationale: a return
needs a departure first. If every report since the flag fits the anchor
track, we can't tell which side is real, so nothing is cleared.

**Everything else unchanged** from commit 0548975: tolerances and caps in
`skytrust/recovery.py` (drones: 145 / 880 / 2,340 / 4,555 m, cap 120 s), all
available tests must pass to close, only movement/dynamics/kinematics flags are
discounted, never rss/route, episode records instead of rewriting.

**Test set:** Week 3 injector drone attack runs only, with simulator seeds that
are never used for any threshold. All attack types the injector produces.

**Metrics, in this order, each case listed:**
1. attack rows wrongly cleared (suspicious without recovery, not with it);
2. attack events lost (caught without recovery, missed with it);
3. real-track rows cleared (the benefit).

**Decision, fixed now:** recovery is turned on for drones only if (1) = 0 AND
(2) = 0 AND (3) > 0. Otherwise it stays off. It stays off for aircraft either
way. Any change to the rule after seeing results is post-hoc, labelled as
such, and needs a fresh attack run with new seeds before it can count.

## Week 3 step 1: simulator radio side, honest/attack data split (2026-12-15)

### Modelling assumptions (stated, not measured)

**Remote ID is the drone's own claim.** Its broadcast (position, velocity) is
what a rogue operator controls and what a GPS-spoofed drone gets wrong in good
faith. Independent evidence has to be measured by someone other than the sender:

**Signal strength** (`skytrust/sim/radio.py`), log-distance path loss:
`rss = -15 dB + receiver gain - 25 * log10(distance_m) + power offset + shadowing + noise`
- path-loss exponent **2.5** (-25 dB/decade): worse than free space, because
  drones fly low;
- **5 receivers**, one at each launch hub, 10 m up, range **~2 km**
  (short-range Bluetooth/Wi-Fi broadcast); the nearest in range reports, else no rss;
- receiver gain offsets fixed per receiver (-1.2 to +1.5 dB, hidden from the
  checks; receivers.csv holds only positions and range);
- transmitter power offset std dev 2 dB (aircraft measured: 2.2), shadowing std
  dev 2 dB varying over ~5 s, noise 1 dB per measurement.

**Network position (independent feed):** the mobile network locates the
drone's registered modem: **true position + ~50 m error** (35 m std dev per
axis), **one fix every 5 s**, 2% of fixes missing. A transmitter that isn't the
registered modem (clone, replay) gets no fix.

### Data separation

- **Honest runs** (`data/sim/honest/<stamp>_s<seed>/`, seeds < 1000) are the
  only data any threshold is set from. `common.load_latest_sim()` reads only
  there. The generator refuses seeds >= 1000.
- **Attack runs** (`data/sim/attacks/<run>/`, seeds >= 1000) are for evaluation
  only; their non-attacked drones count for mixed-stream false alarms, never
  for thresholds.
- Ground truth (true and transmitter positions, attack labels) lives in
  `truth.csv`, joined only in evaluation; the reports never carry it.

### Honest threshold run and re-validation

`20261215_111758_s42`: 40 drones, 60 min, seed 42, wind 10 m/s; 72,000 reports,
58,698 (81%) in range of a receiver, 28,195 network fixes. The clock now runs
in 1 s steps (report every 2 s, fix every 5 s), so the traffic differs from v3.
- dynamics: 0 false alarms (vector change max 5.45 m/s2);
- route: 0 on half B (sideways max 15.1 m, vertical 12.4 m);
- kinematics: re-derivation gives heading 15.6 deg -> **bumped to 16** (the
  rule), rel 0.306 (code 0.32). 0 false alarms on sim half B and legit half B;
  aircraft attack results unchanged;
- RSS: until step 2 the check had only the dataset's receiver and flagged
  10,301 honest drone reports. A measurement from a receiver the check has no
  model for is now UNKNOWN. Combined sim half B: 0 suspicious;
- recovery: re-deriving on this run gives slightly wider drone tolerances
  (150 / 915 / 2,380 / 4,945 m). The **pre-registered values in `recovery.py`
  stay** (145 / 880 / 2,340 / 4,555 m): tighter, which can only make clearing
  harder.

## Week 3 step 2: RSS per receiver and network-position check for drones (2026-12-15)

Fit: `evaluation/fit_independent_drones.py`, honest run `20261215_111758_s42`,
drones split by ID (seed 7). Attack data: none exists yet.

**RSS per receiver.** Positions known; slope and intercept fitted per receiver
on half A, from the *claimed* positions. Baselines are kept per (drone,
receiver): a different receiver means a different baseline. The near-ground
gate never applies to drone receivers.

| receiver | reports (A) | slope dB/decade | intercept |
|---|---|---|---|
| RX1 | 6,061 | -25.00 | -12.62 |
| RX2 | 7,878 | -25.13 | -14.81 |
| RX3 | 8,447 | -24.92 | -15.81 |
| RX4 | 4,463 | -25.31 | -11.06 |
| RX5 | 2,530 | -24.93 | -12.85 |

The fits recover the model's -25 dB/decade. Intercepts absorb the receiver gain
and the average power offset of half A's drones. Step tolerance:
2-in-a-row p99.9 5.94 dB x 1.5 -> **9.0 dB** (aircraft: 5.5). Low-altitude
shadowing makes drone signals noisier, so RSS will only see big changes (an
attacker transmitter far from the real drone, a different power level).
**Half B: 0 false alarms** (28,364 OK, 7,636 unknown, mostly out of range or
building a baseline).

**Network-position check** (`skytrust/checks/network.py`, new): latest network
fix at or before the report (past only), gap = distance - movement since the
fix (reported speed capped at 25 m/s x fix age), 3 reports in a row over the
tolerance -> SUSPICIOUS; no fix in 10 s, or no registered modem -> UNKNOWN.
Half A gap p99 97, p99.9 122, max 154 m -> **tolerance 190 m**. **Half B: 0
false alarms** (gap max 155 m). Limit: an offset under ~190 m passes.

**Combiner:** independent sources are now `rss` and `network` (Remote ID is the
drone's own claim). Honest drones, sim half B: **Trusted 35,972 (99.9%)**,
Consistent 12, Unknown 16, **Suspicious 0**. Aircraft results unchanged (no
network feed for aircraft: network UNKNOWN).

## Week 3 step 3: attack injector, attacks 1-5 (2026-12-15)

Code: `skytrust/sim/attacks.py`, `scripts/inject_attacks.py`; tests:
`tests/test_attacks.py`. Attack runs: `data/sim/attacks/<stamp>_s<seed>/`,
seeds >= 1000 only (the script refuses lower seeds; the honest generator
refuses higher ones). The attack plan uses its own random stream (seed x 7919),
separate from the traffic.

**Who transmits:** attacks 1-3 are the **rogue operator** (the real drone sends
falsified data about itself; rss and network fixes still come from its true
position). Attacks 4-5 are an **external attacker**: a ground transmitter
300-1,500 m from the receiver nearest the victim, with its own power offset,
adding messages alongside the real drone's. It isn't the registered modem, so
it gets no network fix.

| # | type | what changes | parameter ranges |
|---|---|---|---|
| 1 | jump | constant position offset, velocity honest | 100-2,000 m (log-uniform), any bearing |
| 2 | drift | offset grows, reported velocity faked to match | 0.5-3 m/s up to 100-1,000 m, any bearing |
| 3 | position_only | same growing offset, velocity honest | as 2 |
| 4 | clone | victim's track shifted, sent 1 s after each real message | 300-3,000 m (log-uniform), any bearing |
| 5 | replay | victim's messages from earlier re-broadcast | delay 30-600 s; re-stamped to now or old timestamps (50/50) |

Every event: 60-300 s, starts >= 300 s into the run (baselines exist), one
event per attacked drone. Ranges come from plausibility, not from what the
checks catch; they include gentle cases (jumps under the 190 m network
tolerance, offsets inside the 40 m route limit for a few reports).

**Labels:** `events.csv` (attack_id, type, drone, start, end, all parameters);
`truth.csv` per message: attack_id, injected, true drone position (empty for
attacker messages), transmitter position. Events are counted by attack_id.
Reports get an arrival-time column `time`: replays can carry old timestamps,
so streams are ordered by arrival, not by what the message claims.

A smoke-test run (seed 1001, 40 events) checked that the injector works. It was
deleted without running any check on it. **The evaluation uses fresh seeds
after the predictions are pre-registered.**

## Week 3 step 4: GPS spoof inside the simulator (attack 6) (2026-12-15)

A spoofer drags the drone's GNSS fix at **0.3-2 m/s** in a fixed direction
(slow, as real spoofers do, to avoid jumps), for 60-300 s. The autopilot keeps
the *fake* fix on the route, so the **real drone leaves the route while its
reports stay on it**, smooth and self-consistent (reported velocity is the
autopilot's own). When the spoofer stops, the GNSS is right again: the reports
show the drone off route, and it flies back at 3 m/s. The drone transmits
honestly from its true position, so **rss and network see the truth**.

Implemented with per-drone hooks into `simulate()` (`attacks.gps_spoof_hooks`).
Messages sent while spoofed are labelled injected; the return flight after it
is honest (the route check may flag it: the same "which side is real" problem).
Test: reports within 15 m of the honest run while the real drone is 140+ m
away; network fixes follow the real drone. **Honest runs are unchanged:** the
s42 threshold run regenerates identically (72,000 reports, all fields equal).

## Timestamp/replay and duplicate-ID checks (2026-12-15)

Checks: `skytrust/checks/timestamp.py`, `skytrust/checks/duplicate_id.py`;
validation: `evaluation/validate_timestamp.py` (honest data only: Mendeley
label 0 and honest run `20261215_111758_s42`); tests: `tests/test_timestamp.py`,
`tests/test_duplicate_id.py`. Design as approved, with the user's two additions
(slow/stationary messages left out of the content test -> UNKNOWN; in
duplicate-ID, a claimed time not newer than the ID's latest goes to the
timestamp check and never starts a track). Three points were made precise
while building, all **before any attack data was looked at**:

1. **Tests 1-2 confirm on "2 failing messages within 30 s", not "2 in a row".**
   A replay arrives *interleaved* with the live messages (0.5 s after each), so
   every other message passes; "in a row" would never trigger on exactly the
   attack it exists for.
2. **The content-repeat test only applies to a message with a new position
   time** (newer than any seen for this ID). Found on legit half A: 13
   messages repeat an older message's content; 10 are slow/on the ground (the
   user's exclusion), the other 3 are stale positions (position time frozen)
   whose speed or altitude flips between values seen before. A message with no
   new position time is the feed re-sending its latest position. Old-stamped
   replays land there too and are left to tests 1-2; re-stamped replays carry
   a new time and are tested.
3. **Duplicate-ID alternation is counted since the two tracks coexist**: each
   track needs 2 messages since the newer track's first message (within 30 s).
   Counting "2 in the last 30 s" would flag every single jump for 30 s (the
   old track still holds its pre-jump messages); a single jump is the movement
   check's job.

Also: a message stamped in the future (beyond tolerance) never moves "newest"
forward, so one forged clock can't make every later honest message look old.

**Thresholds (half A, p99.9 x 1.5 rounded up; floor where honest data never fails):**

| | aircraft half A | aircraft code | drones half A | drones code |
|---|---|---|---|---|
| age (arrival - last_contact) | max 300, p99.9 298 s -> 447 | **450 s** | 0 | **2 s** (floor) |
| future stamp | never | **2 s** (floor) | never | **2 s** (floor) |
| position time backwards | never | **2 s** (floor) | never | **2 s** (floor) |

- Aircraft age is weak by nature: OpenSky keeps a state vector up to 300 s after
  the aircraft was last heard, so only replays more than ~7.5 min old fail test 1.
- Floors: aircraft timestamps are whole seconds (1 s x 1.5 -> 2 s). Drones: the
  simulator has **no latency or clock error** (timestamp = arrival exactly), so
  the drone 2 s is a **modelling assumption** (honest latency + clock error
  under ~1 s, x 1.5), not a measurement. The validation exercises it but can't
  confirm it: any value would pass on this data.

**False alarms, held-out half B (and half A for reference): 0 everywhere.**

| | timestamp | duplicate-ID |
|---|---|---|
| aircraft half B (127) | 0 (OK 3,921, Unknown 1,823: 1,236 missing speed/heading, 587 slow/ground) | 0 (never a second track) |
| aircraft half A (126) | 0 | 0 (never a second track) |
| drones half B (20) | 0 (OK 35,976, Unknown 24 slow) | 0 (never a second track) |
| drones half A (20) | 0 | 0 |

**Combined (8 checks), honest:** legit half B still 26 suspicious rows, all rss
(unchanged); sim half B 0. More checks answering OK moves legit half B from
Unknown 1,708 to 431 (Consistent 1,040 -> 2,317); Trusted unchanged at 2,970.

**Limitations:**
- A replay re-stamped to now *with small noise added to the content* passes the
  timestamp check; it is left to movement, duplicate-ID, rss and network.
- Duplicate-ID can't separate two transmitters closer than one report
  interval's reachable distance (drones 40-65 m, aircraft ~0.4-3.8 km). A
  replay of a hovering or slow drone's recent messages may be reachable.
- Hovering drones and parked aircraft are UNKNOWN for the content test: a
  replay of a hovering drone is not seen by it.

## FROZEN THRESHOLDS (2026-12-15)

Frozen before the pre-registered predictions and before the first attack
evaluation (no drone attack data has been evaluated; Mendeley attack rows have
not been run through the timestamp or duplicate-ID checks). **Any change after
this commit is post-hoc**: labelled as such, and it needs a fresh attack run
with new seeds to count. Source of truth is the code; this table must match it.

| check | parameter | aircraft | drones | origin |
|---|---|---|---|---|
| movement | speed limit + noise | 350 m/s + 300 m | 25 m/s + 15 m | physics; legit / sim max |
| movement | longest judged gap | 300 s | 60 s | design |
| movement | sticky suspicious window | 60 s | 60 s | design |
| dynamics | max acceleration + allowance | 5 m/s2 + 2 m/s (speed) | 6 m/s2 + 2 m/s (velocity vector) | physics |
| dynamics | max turn rate + allowance | 6 deg/s + 3 deg (>= 50 m/s) | n/a (in vector) | physics |
| dynamics | longest judged gap | 60 s | 20 s | design |
| kinematics | window / min points / min span | 30 s / 3 / 18 s | 8 s / 4 / 5 s | design |
| kinematics | speed tolerance abs / rel | 5 m/s / 9% | 2 m/s / 32% | split-half |
| kinematics | heading tolerance | 5 deg (>= 50 m/s) | 16 deg (>= 3 m/s) | split-half |
| kinematics | turning = headings spread over | 10 deg | 10 deg | design |
| kinematics | persistence | 2 windows | 2 windows | design |
| rss | curve | Mendeley receiver 40.672 N 73.398 W, -17.13 dB/dec, -4.36 | per receiver RX1-RX5, -24.9..-25.3 dB/dec | split-half fit |
| rss | step tolerance | 5.5 dB | 9.0 dB | split-half |
| rss | persistence / baseline / min reports | 2 / 60 s / 3 | same | design |
| rss | baseline freeze max | 300 s | 300 s | design |
| rss | max position age; valid rss | 15 s; -100..-20 dB | same | design |
| rss | near-ground gate (< 1,000 m and < 20 km) | **off** (post-hoc, comparison only) | never applies | post-hoc |
| route | corridor (declared default) | n/a (no flight plans) | 30 m sideways, 20 m vertical | error budget |
| route | GPS allowance / persistence | n/a | 10 m, 15 m / 3 reports | 5 x GNSS sd; design |
| network | tolerance | n/a (no feed) | 190 m | split-half |
| network | max fix age / speed cap / persistence | n/a | 10 s / 25 m/s / 3 reports | design |
| timestamp | message age (arrival - own timestamp) | 450 s | 2 s | split-half; drone floor assumed |
| timestamp | future stamp / backwards position time | 2 s / 2 s | 2 s / 2 s | floors |
| timestamp | confirmation (tests 1-2) | 2 failures within 30 s | same | design |
| timestamp | content-repeat memory / slow cutoff | 15 min / 1 m/s or on ground | same | design |
| duplicate-ID | reachability | movement limits (350 m/s + 300 m) | movement limits (25 m/s + 15 m) | physics |
| duplicate-ID | window / messages per track / max tracks | 30 s / 2 / 4 | same | design |
| combiner | suspicious / trusted rule | any check suspicious; >= 2 OK incl. rss or network | same | design |
| combiner | lost contact | 60 s | 60 s | design |
| recovery | **off** for both (drone rule pre-registered above) | position/speed tol 0-10 s 500 m / 25 m/s; 10-30 s 2,800 m / 34 m/s; cap 30 s | 0-10 s 145 / 25; 10-30 s 880 / 27; 30-60 s 2,340 / 26; 60-120 s 4,555 / 26; cap 120 s | split-half |
| recovery | signal test | 5.5 dB | 5.5 dB | = rss aircraft step |

Data: honest thresholds from `20261215_111758_s42` (sim) and Mendeley label 0,
halves by ID with seed 7. Attack runs use seeds >= 1000 only.

## Future work: ML (dropped from scope, 2026-12-15)

The ML anomaly layer is out of scope. Reason: the labelled dataset has
shortcuts a model would learn instead of the physics, so it would score
falsely well:
- **Self-consistent attacks:** the Mendeley generator builds fake positions from
  the fake velocity and heading, so attack rows have exactly 0.0 deg heading
  error; "too perfect = attack" is an artefact, and real attackers' messages
  carry noise.
- **Synthetic doppler:** attack rows draw doppler from ~232 reused values
  (-186..+201 Hz) unrelated to speed, so |doppler| > 201 means "certainly legit".
- **Flat ghost rss:** ghost aircraft have rss in a narrow -70..-63 band whatever
  their distance.
A high score on this dataset would mostly measure how well a model detects
the generator, not attacks.

Any future ML should:
- be trained on **our own simulated attacks** (injector + in-simulator GPS spoof,
  with realistic noise) or on **fresh receiver data** (own RTL-SDR, see Future
  work above), never on the Mendeley shortcuts;
- be **compared against the rules baseline** (the frozen thresholds above) on the
  same held-out data, per attack type, including false alarms and delay;
- report results with and without the shortcut-prone features, and treat a
  surprisingly high score as a warning, not a win.

## PRE-REGISTERED PREDICTIONS: drone attack evaluation (written 2026-12-15)

Written after the threshold freeze (commit 35b1c6e) and **before any attack run
exists** (data/sim/attacks/ is empty). Reasoned from the frozen thresholds and
the injector's parameter ranges only; expected fractions below come from
sampling those ranges, not from any run.

**Runs:** seeds **1101, 1102, 1103** (never used before), injector defaults: 64
drones, 60 min, 8 events per type -> **24 events per type, 144 events, 48 attacked
drones + 16 clean drones per run (48 clean in total)**. Wind is drawn per seed.

**Definitions (fixed now):**
- An event is **caught** if the combined label is SUSPICIOUS on any message of the
  victim ID arriving in [start, end + 1 s]. External attacks (clone, replay) share
  the ID, so a flag on the real drone's messages in the window counts.
- **Delay** = first such message's arrival - start.
- A check **caught** the event if that check said SUSPICIOUS on any such message.
- **False alarms:** SUSPICIOUS on clean drones (all their messages) and on
  attacked drones before their event starts. Reported as rows and stretches.
- **After-end flags** (real track flagged after the attack ends) are reported
  separately, not counted as detections or false alarms.
- **Variants** (gentle = below some check's tolerance), fixed now: jump offset
  < 190 m / 190-400 m / >= 400 m; drift and position_only final offset
  (min(rate x duration, max_offset)) < 250 m / >= 250 m; clone shift < 500 m /
  >= 500 m; replay old timestamps / re-stamped; gps_spoof final drag
  (rate x duration) < 200 m / 200-250 m / >= 250 m.

### Per attack type

| type | predicted catching checks | predicted NOT catching | combined | delay median |
|---|---|---|---|---|
| 1 jump | movement >= 22/24, kinematics >= 18/24, route 15-22, network 13-19 (offset >= ~250 m), rss 4-10 | dynamics 0, timestamp 0, duplicate-ID 0 | **23-24 / 24** | **0 s** (first falsified report) |
| 2 drift | route 15-22, network 8-14 | movement 0, dynamics 0, kinematics 0, timestamp 0, duplicate-ID 0; rss <= 3 | **18-23 / 24** | **20-90 s** |
| 3 position_only | same as drift, plus kinematics <= 4 | movement 0, dynamics 0, timestamp 0, duplicate-ID 0; rss <= 3 | **18-23 / 24** | **20-90 s** |
| 4 clone | duplicate-ID 24/24 (within 4 s), movement 24/24, kinematics >= 20/24 | network 0 and route 0 (alternation resets their 3-in-a-row), dynamics 0, timestamp 0; rss <= 5 | **24 / 24** | **0-1 s** |
| 5 replay, old timestamps | timestamp all (2nd replayed message) | movement 0 and duplicate-ID 0 (left to timestamp by design), network 0, route 0, dynamics 0; rss <= 3 of all replays; kinematics: **no confident prediction** (not designed for out-of-order times) | **all** | **<= 3 s** |
| 5 replay, re-stamped | timestamp all (content repeat), duplicate-ID >= 80%, movement >= 80% | network 0, route 0 (replayed positions are honest on-route positions), dynamics 0 | **all** | **<= 2 s** |
| 6 gps_spoof | network only: 5-11 / 24 | movement, dynamics, kinematics, route, timestamp, duplicate-ID 0 during the attack; rss <= 2 | **5-11 / 24** | **100-250 s** |

Reasoning in one line each:
- **jump:** a >= 100 m step in 2 s breaks movement's 65 m allowance; velocity is
  honest, so dynamics sees nothing; network needs the offset over ~250 m (69%
  of draws).
- **drift / position_only:** at most 3 m/s extra stays inside every motion
  limit, and drift is self-consistent. Detection is route (40 m sideways,
  unless the offset runs along the leg) and network (46% of draws end >= 250 m).
- **clone:** shifted 300-3000 m, so every clone message is a jump from the real
  one 1 s before, and the ID has two alternating tracks. Network and route need
  3 in a row, but the real messages reset them.
- **replay:** old-stamped copies fail age (30-600 s vs 2 s) and time order;
  re-stamped copies are exact content copies.
- **gps_spoof:** reports stay on route and self-consistent; only the network
  sees the real drone, once the drag exceeds ~190 m + allowance.

### Predicted misses (each would make a prediction wrong if it doesn't hold)
- **gps_spoof:** every event with final drag < 200 m is missed (~56% of draws);
  >= 75% of events with drag >= 250 m are caught.
- **drift / position_only:** every missed event has final offset < 300 m; the
  misses are offsets running roughly along the route leg (route can't see
  them) that never reach network's tolerance.
- **jump:** at most 1 miss in total, if any, a < 190 m jump roughly along the
  direction of flight.
- **clone, replay:** no misses.

### After the attack ends (real track flagged)
- jump, drift, position_only: movement flags the return jump in most events
  with offset > 65 m. Sticky for 60 s.
- gps_spoof: >= 18 / 24 events get route and/or movement flags *after* the
  spoof ends (the GNSS snaps back by the drag; the drone is off its route).
  These are honest messages: the "which side is real" problem.

### False alarms
- **Clean drones (48 in total): 0 SUSPICIOUS rows.**
- **Attacked drones before their event starts: 0.**

### Recovery test (rule pre-registered above, drones only)
Implemented exactly as written. One detail is fixed now: the report that opens
the episode counts as "in the same episode" for the seen-off test.
- (1) attack rows wrongly cleared: **0-2**. If any, from a jump of 145-250 m
  roughly along the route: route and network don't flag it, so only
  movement/kinematics flags remain, and those get discounted.
- (2) attack events lost: **0**.
- (3) real-track rows cleared: **> 0** (returns after jumps and drifts within the
  120 s cap).
- **Predicted decision: recovery stays OFF** (we expect (1) >= 1), confidence
  ~60%. If (1) = 0, (2) = 0 and (3) > 0 it is turned on for drones, as
  pre-registered.

## RESULTS: drone attack evaluation vs predictions (2026-12-15)

Script: `evaluation/evaluate_attacks.py`. Runs `20261215_120617_s1101`,
`20261215_120631_s1102`, `20261215_120645_s1103` (wind 4.9 / 7.8 / 5.2 m/s),
144 events, thresholds frozen (35b1c6e), predictions committed first (d2630f3).
The pre-registered rule was implemented as `Combiner(departure_rule=True)`.

**Flaw in my pre-registered "caught" definition.** The window [start, end + 1 s]
was meant to let the clone's messages (1 s after each real one) count. But for
rogue and gps_spoof attacks the first *honest* report after the attack (the
jump back) can land in that extra second, so a flag on the real drone counted
as a detection. Both counts are below. **The strict count (flag on a falsified
message) is the honest one**; it changes drift 22 -> 22, position_only 23 -> 21,
gps_spoof 15 -> 11.

### Per type (strict count; pre-registered definition in brackets where different)

| type | events | caught | predicted | per check (strict) | delay median / max |
|---|---|---|---|---|---|
| jump | 24 | **24** | 23-24 ✔ | movement 24, kinematics 23, route 24, network 21, rss 13, dup-ID 1 | 1.0 / 1.9 s |
| drift | 24 | **22** | 18-23 ✔ | route 21, network 17, rss 9; others 0 | 41 / 168 s |
| position_only | 24 | **21** [23] | 18-23 ✔ | route 21, network 15, rss 8, kinematics 4 | 47 / 181 s |
| clone | 24 | **24** | 24 ✔ | dup-ID 24, movement 24, rss 4; kinematics 0 | 2.0 / 2.9 s |
| replay | 24 | **23** | all ✘ | timestamp 23, movement 16, dup-ID 16, dynamics 16, rss 2 | 1.6 / 4.4 s |
| gps_spoof | 24 | **11** [15] | 5-11 ✔ (edge) | network 11, rss 3 | 148 / 213 s |

**False alarms: 0** on the 48 clean drones (86,400 messages; 0 for every check),
**0** on attacked drones before their attack. As predicted.

### Where the predictions were wrong
- **Replay: 1 miss (A034, re-stamped, delay 357.5 s), predicted none. A real
  hole, see below.**
- **Per-check counts I underestimated:** jump route 24 (pred. 15-22), network 21
  (13-19), rss 13 (4-10); drift network 17 (8-14), rss 9 (<= 3); position_only
  network 15 (8-14), rss 8 (<= 3); gps_spoof rss 3 (<= 2). Rss sees rogue
  offsets far more often than predicted: drone receivers are close (< 2 km),
  so a few hundred metres changes the claimed distance by a large ratio.
- **Clone: kinematics 0, predicted >= 20.** Alternation defeats its 2-windows-in-
  a-row persistence, the same mechanism I predicted for network and route but
  missed for kinematics.
- **Replay: dynamics 16, predicted 0.** Re-stamped copies alternate the live
  velocity with a velocity from 30-600 s ago, 0.5 s apart: an impossible change.
- **Delays:** jump "0 s" and clone "0-1 s" were wrong as written. Delay is from
  the event start to the first attacked message, and drones report every 2 s
  (clones 1 s later), so it can't be 0. Measured 1.0 s and 2.0 s: the first
  attacked message in both cases. Old-stamped replay ">= 2nd copy, <= 3 s":
  median 4.3 s.
- **gps_spoof "every drag < 200 m missed":** 1 of 14 was caught (A046 in s1101,
  drag 194 m, by network at 143 s). The boundary was about 10 m off.
- **Duplicate-ID caught 1 jump (s1103 A003, 157 m), predicted 0.** Its reason was
  "two tracks 0.03-0.07 km apart". Likely cause: a stale track's reachable
  distance keeps growing (25 m/s x time since its last message), so the old
  track becomes reachable again, and "join the closest" moves messages between
  the two tracks. It flagged an attack here, but it is a design weakness, not
  a detection mechanism. It gave 0 false alarms on all honest drones.

### Predictions that held
- Every type's combined rate except replay; clone 24/24 with dup-ID 24/24;
  network and route 0 on clone and replay (alternation).
- **Movement 0 on drift, position_only and gps_spoof** (strict). Every movement
  flag on them was the honest return.
- dynamics 0 on all rogue attacks and on gps_spoof; timestamp and dup-ID 0 on
  rogue attacks; kinematics <= 4 on position_only, 0 on drift.
- **Misses:** every missed drift/position_only has final offset < 300 m (57, 187;
  55, 82, 133 m). gps_spoof >= 250 m: 8/8 caught (predicted >= 75%). 0 jump
  misses (predicted <= 1).
- gps_spoof after-end flags on 22/24 events (predicted >= 18): the real drone
  flagged after the spoof ends.

### Every missed event (strict)
| run | id | type | size | duration | why |
|---|---|---|---|---|---|
| s1101 | A012 | drift | 187 m | 82 s | under network tolerance, along route |
| s1101 | A016 | drift | 57 m | 61 s | under every tolerance |
| s1102 | A021 | position_only | 55 m | 68 s | under every tolerance |
| s1103 | A021 | position_only | 82 m | 64 s | under every tolerance |
| s1103 | A024 | position_only | 133 m | 90 s | under network tolerance, along route |
| s1102 | A034 | replay (re-stamped) | delay 357.5 s | 278 s | **same-timestamp hole, below** |
| s1101 | A042, A043, A044 | gps_spoof | drag 38, 91, 180 m | 72, 203, 166 s | drag under network tolerance |
| s1102 | A042, A044, A045, A047 | gps_spoof | drag 68, 104, 129, 40 m | 64, 153, 76, 70 s | drag under network tolerance |
| s1103 | A041, A042, A044, A046, A047, A048 | gps_spoof | drag 93, 146, 128, 96, 155, 28 m | 132, 130, 102, 160, 102, 61 s | drag under network tolerance |

(The pre-registered definition additionally "caught" s1102 A021, s1103 A024
and 4 gps_spoof events, only via the honest return.)

### Finding: same-timestamp replay is invisible to every check
A034's delay was 357.5 s and copies arrive delay + 0.5 s after the originals:
358 s, a whole number of 2 s report periods. So **every replayed copy carried
exactly the same timestamp as a live message**, 2.4 km away. Each check treated
it as a re-send of the latest position:
- movement, dynamics, rss: "time did not increase";
- duplicate-ID: not newer, so left to the timestamp check (by design);
- timestamp: not a new position time, so no content test; age 0; not backwards;
- network: same time as the last message, so it reused that result (OK).
Combined label on the replayed copies: **Trusted**. A deliberate attacker can
do this on purpose: copy the live message's timestamp. The gap is that **no check
owns "same claimed time, different content"**. A natural fix is in the
timestamp check: a message with the same position time as the newest but a
different position (beyond noise) is a conflicting duplicate -> fails test 2.
**Not fixed: it would be post-hoc** and needs a fresh run with new seeds to count.

### Pre-registered recovery test
| metric | predicted | result |
|---|---|---|
| (1) attack rows wrongly cleared | 0-2 | **29** ✘ |
| (2) attack events lost | 0 | **0** ✔ |
| (3) real-track rows cleared | > 0 | **320** of 7,727 flagged real-track rows ✔ |
| decision | OFF (~60%) | **OFF** ✔ |

**Recovery stays off for drones** (and for aircraft). All 29 wrongly cleared rows are on
**5 jump events**: s1102 A005 (<190 m, 8 rows), A007 (<190 m, 8), A008 (190-400
m, 3); s1103 A003 (<190 m, 4), A005 (190-400 m, 1), A002 (190-400 m, 5). The
mechanism was the predicted one: a jump that route and network don't flag. The
onset report counts as "seen off", then a later fake report lies within the
widened tolerance (10-60 s gap: 880-2,340 m) and closes the episode. My
magnitude estimate missed two things:
- jumps up to ~400 m qualify, not only 145-250 m;
- after a close, the "recovering" chain discounts every following fake report
  that continues the previous one, so one wrong close becomes 3-8 rows.
**Departure then return is not enough evidence when the departure is the
attack itself.** The same objection as on the Mendeley data, now on drones.

## POST-HOC: same-timestamp rule in the timestamp check (2026-12-15)

**Post-hoc: added after the drone attack results above, which stay the
headline and are not re-run.** Only the timestamp check changed.

**Rule:** test 2 (time order) also fails when a message's position time
**equals** the newest one seen for this ID but its position is more than the
movement check's noise allowance away (15 m drones, 300 m aircraft). Two
different positions can't share one timestamp. The confirmation rule is the
same as test 2's (2 failures within 30 s). **No threshold was added or changed:**
the distance is the movement check's existing allowance. The switch
`timestamp.SAME_TIME_CONFLICT` exists only to measure the effect.

**Honest data:** the rule never fires. 0 messages on legit half A/B and honest
drone half A/B; combined labels on half B identical to before (aircraft 26 rss
rows as before, drones 0).

**Fresh runs:** seeds **1201, 1202, 1203** (never evaluated), 72 drones, 8
events per type (16 clean drones per run, as before). A seventh type was added
to the injector, **`replay_sametime`**: the deliberate form of the A034 miss,
where each replayed copy carries the exact timestamp of the live message it
follows (arrives 0.1 s later). It is selectable by name only; the default plan
is unchanged (seed 1101's plan reproduces exactly; tested).
Script: `python evaluation/evaluate_attacks.py --seeds 1201,1202,1203 --tag posthoc --no-recovery --compare-without-fix`.

**Effect, same streams, rule off vs on (strict count):**

| type | events | rule off | rule on |
|---|---|---|---|
| replay_sametime | 24 | 10 (rss only) | **24** (timestamp 24, delay median 3.3 s, max 4.0 s) |
| all six other types | 144 | 126 | 126 (no event changed) |

**Replication of the other types on fresh seeds (strict, rule on):** jump 24/24,
drift 24/24, position_only 21/24, clone 24/24, replay 24/24, gps_spoof 9/24.
These are consistent with the headline: misses are again position_only under
~120 m (56, 106, 117 m) and gps_spoof with drag < 200 m (15 events, 46-186 m).

**False alarms:** clean drones **0** (86,400 messages, rule on or off). But **2
honest rows on attacked drones before their attack started**, both from the drone
**rss** check: s1202 ~d00031 (RX3, 10.1 dB, 832 s before its clone) and s1203
~d00035 (RX4, 9.7 dB, 2,868 s before its replay), each a single row just over
the frozen 9.0 dB step tolerance. They don't come from this rule (rss is
unchanged, and the counts are identical with the rule off). **The first drone
false alarms seen: 2 of 249,189 honest messages** (pre-registered runs: 0 of
217,092). Tolerance not changed (frozen).

**Status:** the rule is now in the code (default on). It counts as tested on
fresh seeds, but it remains a post-hoc addition and is reported separately.
