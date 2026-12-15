# Round 8: read-only diagnosis of approach poses, AMCL range and contacts (事後分析)

User approval 2026-12-15 (round 8). Offline only: no settings changed, no episodes, no restarts, model service
untouched. Inputs: the v1.5 E1/E2 logs, the `stuck_costmaps` snapshots, the static map + keepout mask, `objects.json`
(truth, evaluation only) and the 360° clouds recorded for `static_replay` (scratch, not in the repo).

Script: `approach_diag.py`; output: `results_r8/approach_diag.json`. The global costmap is **reconstructed**
(static map + keepout, Nav2 inflation radius 1.0 / scaling 0.3 / inscribed 0.39 m, optionally one recorded 360° scan
projected with the true pose); it approximates, not reproduces, the costmap Nav2 held (推論).

## 1. reception-from-c2

| Map | Chosen | Cost | Cost-ok candidates | Rejected by cost | Cost at (−1.45,−0.80) | Cost at (−2.40,0.80) |
|---|---|---|---|---|---|---|
| A static + keepout (≈ v2.2 first decision, front 180° scan faces away) | (−1.45, −0.80) | 97 | 235 | 25 | 97 | 93 |
| B = A + one 360° scan 1 m from c2 | (−2.45, 0.60), path 10.7 m | 97 | 133 | 127 | 99 | 99 (in B; live 93 at decision) |

* The order (ring → path → cost) did not change; the candidate set did: the 360° scan with the 10 m global obstacle
  range marks the counter front, the front candidates become inscribed (99) and drop out; the remaining ring-0.3
  candidates are behind the counter (推論; E1 chose (−2.40, 0.80), live cost 93).
* At STUCK time (logged global crop, L4_rep1_S0) the whole strip behind the counter (x −3.2…−2.0, y 0.3…2.3),
  (−2.4, 0.8) included, is 99, and the entrance at y ≈ 2.4–2.6 has lethal/inscribed cells (已查證).
* The goal was plannable at first (L4_rep3 reached it, 0.19/0.23 m) and became unplannable once the counter's inside
  was observed (推論).

Episode goal sequences (robot pose = AMCL estimate when the goal was sent):

| Episode | Result | Third goal | Robot when the 2nd goal failed |
|---|---|---|---|
| L4_rep3 S0/S1 | DONE | – (first goal reached) | – |
| L8_rep1 S0, L8_rep2 S0/S1 | DONE | Straight4 → (−2.95, 1.35) | inside the gap, ≈ (−2.9, 1.5) |
| L8_rep3 S1 | STUCK | Straight5 → (−2.95, 0.15) | inside the gap, (−2.85, 1.75) |
| L4_rep1 S0, L4_rep2 S0, L8_rep3 S0 | STUCK | front side (−1.45, 0.05 / 1.75) | backed out to ≈ (−4.0, 3.3) |
| L4_rep1 S1, L4_rep2 S1, L8_rep1 S1 | STUCK | (−3.05, −1.15) / (−2.95, 0.55) / front | ≈ (−4.1, 3.4) |

## 2. N2 approach poses

| Object | Pose | Live cost | ≤0.6 m lethal / inscribed (A) | Nav2 error | End |
|---|---|---|---|---|---|
| SM_Plant10 | (−2.9, −11.2) | 93 | 5 / 260 | 103 FollowPath INVALID_PATH, 7 recoveries | (−5.90, −10.05), 3.4 m away, at BP_PanicDoor5 |
| SM_Plant14 | (−5.8, 1.4) | 97 | 18 / 170 | 208 ComputePathToPose NO_VALID_PATH, 21 recoveries | (−5.73, 1.90), touching SM_Wall_corner_outside5 |

Cells with a path, cost < 99 and ≤ 1.0 m from the box (map A): Plant10 182 (all cost ≥ 91), Plant14 628 (one with
cost ≤ 90 at 0.45 m).

## 3. Approach rule

Current rule `navagent/goals.py` `GoalValidator.approach`: 0.30–0.50 m from the box, ≤ 2.0 m from its centre,
`pose_ok`, cost ≤ 98 at base_link and body centre, reachable (`path_lengths`), order ring → path → cost.
In the 18-pose re-check the 3 failures had cost 93/93/97, the 15 successes 84–97: cost does not separate them.
Proposal (not adopted, user decision 2026-12-15: no cost threshold, 0.5 m kept): threshold 90 within 0.5 m leaves
5/18 objects with a pose; within 1.0 m 17/18 (0.45–0.75 m from the box).

## 4. AMCL

Running values: `laser_max_range` 100.0, `laser_min_range` −1.0, `laser_likelihood_max_dist` 2.0 (the "2.0" reported
before). Beams of the 360° scan ending within 0.10 m of mapped structure, info-desk route:

| s (m) | ≤ 2 m | ≤ 5 m | ≤ 10 m | finite ≤ 10 m |
|---|---|---|---|---|
| 5 | 25 | 151 | 263 | 268 |
| 6 | 0 | 141 | 256 | 278 |
| 7 | 20 | 156 | 268 | 285 |

## 5. Idle contact and PhysX log

The idle `SM_Plant12` contact (found 1570.85 s and 1578.73 s, impulse 0, separation 0.024 m, lost 4721 s) has no
cmd_vel/odometry record; the last known pose (check d, 199 s) puts the wheel ≈ 1.3 m from the plant box, so the event
is likely a reporting artefact (推論). `sim.log` grows ≈ 5 MB/h outside contact bursts; no disk risk.
