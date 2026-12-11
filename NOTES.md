# SkyTrust notes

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
