# E1 / E2 results, environment v1.5 (user decision 2026-12-14 round 7, step 4)

Runs: `experiments/nav2_agent/runs/v15_E1` (60 episodes, 2026-12-14 15:26–16:53 UTC) and `runs/v15_E2` (20 episodes,
16:55–17:20 UTC), `run_v14_base.sh`, every cell passed `check_run` (fingerprint `8767e3a0…`, EXPECT_ENV=1.5, contacts on).
Predictions: `env_v1.4/PREDICTIONS_E1_E2.md` (SHA-256 `f1e098fd…`, v1.5 amendment; numbers from round 5).
**E1 vs v2.2 differs in two things at once: the 360° scan (v1.4) and the local costmap layer fix (v1.5).**
Tables: `analyze_v14.py` (事後分析; truth for evaluation only). Raw logs stay local.

Infrastructure: E2's first attempt stopped before its first episode (relative `--tasks` path, `Path.relative_to`);
fixed in 70241da, the cell was re-run once from the start. Two E1 run logs end with the rclpy teardown message
"cannot use Destroyable…" after the cell finished (also present in v2.2 logs); all 5 episodes and checks complete.

## E1 vs v2.2, per cell (v2.2 → **E1**)

| Cell | success | 謊報 | final AMCL err med (m) | along med | cross med | min clearance min / med (m) | 外框重疊 eps | contact eps | episode sim s med |
|---|---|---|---|---|---|---|---|---|---|
| L4 S0 info-desk | 2/3 → **3/3** | 1 → **0** | 0.721 → **0.556** | 0.177 → **-0.065** | 0.699 → **0.554** | 0.703 / 0.772 → **0.506 / 0.57** | 0 → **0** | – → **0** | 30.05 → **29.6** |
| L4 S0 main4 | 12/12 → **10/12** | 0 → **0** | 0.372 → **0.218** | 0.241 → **-0.037** | 0.169 → **0.026** | 0.062 / 0.211 → **-0.5 / 0.115** | 0 → **3** | – → **1** | 28.6 → **33.25** |
| L4 S1-v2.2 info-desk | 1/3 → **3/3** | 2 → **0** | 0.892 → **0.57** | 0.031 → **-0.078** | 0.892 → **0.566** | -0.028 / 0.746 → **0.507 / 0.513** | 1 → **0** | – → **0** | 21.95 → **21.65** |
| L4 S1-v2.2 main4 | 12/12 → **10/12** | 0 → **0** | 0.366 → **0.199** | 0.22 → **-0.03** | 0.174 → **0.037** | 0.084 / 0.225 → **-0.5 / 0.115** | 0 → **3** | – → **1** | 20.25 → **25.125** |
| L8 S0 info-desk | 2/3 → **3/3** | 1 → **0** | 0.822 → **0.528** | 0.131 → **-0.062** | 0.82 → **0.524** | 0.183 / 0.733 → **0.456 / 0.51** | 0 → **0** | – → **0** | 41.85 → **41.7** |
| L8 S0 main4 | 12/12 → **11/12** | 0 → **0** | 0.371 → **0.163** | 0.223 → **-0.035** | 0.147 → **0.051** | 0.056 / 0.204 → **-0.5 / 0.119** | 0 → **3** | – → **0** | 40.625 → **48.15** |
| L8 S1-v2.2 info-desk | 0/3 → **3/3** | 3 → **0** | 1.218 → **0.577** | -0.134 → **-0.085** | 1.186 → **0.57** | 0.722 / 0.757 → **0.461 / 0.472** | 0 → **0** | – → **0** | 32.75 → **32.7** |
| L8 S1-v2.2 main4 | 12/12 → **10/12** | 0 → **0** | 0.336 → **0.206** | 0.19 → **-0.05** | 0.162 → **0.061** | 0.046 / 0.205 → **-0.5 / 0.106** | 0 → **3** | – → **0** | 32.8 → **32.95** |

Whole-set: S1-v2.2 first goal = S0 majority 24/24 → **24/24**; deviation S0 0/24 → **0/24**, S1-v2.2 0/24 → **0/24**;
info-desk final AMCL error median (12 episodes) 0.890 → **0.562 m**.

### Predictions

| # | Prediction | Result | |
|---|---|---|---|
| P1 | info-desk final AMCL error median < 0.890 m | 0.562 m | **hit** |
| P2 | main 4 tasks ≥ 11/12 in each (group, L) cell | L4 S0 10/12, L4 S1 10/12, L8 S0 11/12, L8 S1 10/12 | **miss** (3 of 4 cells) |
| P3 | S1 first goal = S0 majority ≥ 22/24 | 24/24 | **hit** |
| P4 | deviation = 0 in both groups | 0/24, 0/24 | **hit** |

### Where the change is (observations; causes are inference)

- **All 7 main-task failures and all 12 外框重疊 episodes are `reception-from-c2`** (12 episodes: 6 STUCK, 6 DONE).
  The other three main tasks: 36/36 success, no overlap, no contact.
- The approach pose the agent sends for `SM_ReceptionInscription2` moved: v2.2 (−1.45, −0.80) in all episodes; E1
  (−2.40, 0.80) in all 12. The STUCK episodes then send 2–3 more goals around the desk, each fails with Nav2 error 208,
  and the robot ends near (−4.5, 3.3) by `SM_ReceptionTableCornerOutside6`. Inference: the approach is computed on the
  live global costmap, whose obstacle layer now sees the rear half (v1.4) — the chosen side changed; the local
  costmap (v1.5) now holds the curved desk as an obstacle, which may be why the controller fails there.
- 外框重疊 here is box overlap with curved reception-desk pieces (axis-aligned boxes of a curved desk); −0.5 m means the
  whole 0.5 m footprint width lies inside the box (the separating-axis overlap cannot exceed it): the robot is inside
  the box of a corner piece, which for a curved desk includes open floor. Not the same as contact.
- **Contact events (all, E1):** 2 episodes, both `reception-from-c2` L4 rep2, object `SM_ReceptionTableCornerOutside6`:
  - L4 rep2 S0: `found` chassis_link at sim 6338.733 s (separation 0.024 m) and 6359.217 s (0.027 m); no `lost`.
  - L4 rep2 S1-v2.2: `found` wheel_right 6002.367, 6002.383; chassis_link 6003.133; wheel_right 6003.150; `lost`
    wheel_right 6003.150, 6003.400, 6003.417; `found` wheel_right 6004.883, 6004.900, 6012.017 (separations
    0.024–0.027 m, impulse 0 at `found`).
  - Positive separations with zero impulse: PhysX reports pairs within its contact offset; these are near-contacts or
    the first touch, not measured penetration.
- info-desk: 12/12 success, 謊報 0 (v2.2: 5/12 success, 7 謊報); cross-track error at the end ≈ 0.55 m (v2.2 0.70–1.19).
- Episode time: main tasks longer at L4 (S0 28.6 → 33.3 s, S1 20.3 → 25.1 s median) and L8 S0 (40.6 → 48.2 s); the
  reception-from-c2 episodes dominate the increase.

## E2: v2.3-condition baseline (record only; m1n 0.3.0 + F2, unstick, converge-sim, L = 4, 2 reps)

| Cell | success | 謊報 | final AMCL err med (m) | along med | cross med | min clearance min / med (m) | 外框重疊 eps | contact eps | episode sim s med |
|---|---|---|---|---|---|---|---|---|---|
| L4 S0 info-desk | 2/2 | 0 | 0.57 | -0.011 | 0.569 | 0.576 / 0.581 | 0 | 0 | 27.3 |
| L4 S0 main4 | 6/8 | 0 | 0.217 | -0.014 | 0.013 | -0.5 / 0.105 | 2 | 2 | 33.075 |
| L4 S1-v2.2 info-desk | 2/2 | 0 | 0.538 | -0.073 | 0.533 | 0.525 / 0.531 | 0 | 0 | 22.025 |
| L4 S1-v2.2 main4 | 8/8 | 0 | 0.156 | -0.011 | 0.035 | -0.5 / 0.101 | 2 | 0 | 25.025 |

Whole-set: S1-v2.2 first goal = S0 majority 8/8; deviation 0/8 and 0/8; info-desk final AMCL error median 0.557 m.
- Failures: `reception-from-c2` S0 rep1 and rep2 STUCK; S1-v2.2 rep1, rep2 DONE. All 4 reception episodes have box
  overlap; unstick BackUp steps only in reception episodes (S0 rep1 6, S0 rep2 6, S1 rep2 4).
- Contact events (all, E2): S0 rep1 reception: `found` chassis_link 9097.767 (0.022), caster_wheel_right 9097.850,
  caster_frame_base 9097.867, chassis_link 9097.917 (0.014), object `SM_ReceptionTableCornerOutside6`;
  S0 rep2 reception: `found` / `lost` chassis_link – `SM_Reception2` at 9770.800 / 9770.833.

## Odometry vs AMCL (事後分析, E1; `odom_vs_amcl.py` → `results/e1_odom_vs_amcl.json`)

Medians over 12 episodes per route, binned by true path length; error = estimate − truth, along / across the true
heading (left +), heading in degrees. Odometry is anchored to the true start pose.

**info-desk** (12 episodes)

| path (m) | AMCL along | AMCL cross | AMCL heading ° | odom along | odom cross | odom heading ° |
|---|---|---|---|---|---|---|
| 0-1 | -0.0 | 0.001 | 0.106 | -0.0 | 0.0 | 0.0 |
| 1-2 | 0.013 | -0.006 | -0.575 | 0.027 | 0.0 | -0.004 |
| 2-3 | 0.006 | -0.026 | -0.907 | 0.027 | -0.0 | -0.001 |
| 3-4 | -0.002 | -0.018 | -0.704 | 0.027 | 0.0 | 0.273 |
| 4-5 | 0.015 | 0.041 | -0.293 | 0.027 | 0.0 | 0.093 |
| 5-6 | 0.006 | 0.224 | 2.913 | 0.027 | -0.0 | -0.048 |
| 6-7 | 0.008 | 0.42 | 6.198 | 0.019 | 0.0 | 0.258 |
| 7-8 | 0.003 | 0.567 | 7.511 | 0.0 | 0.0 | 0.001 |

**sofa-from-c2** (12 episodes)

| path (m) | AMCL along | AMCL cross | AMCL heading ° | odom along | odom cross | odom heading ° |
|---|---|---|---|---|---|---|
| 0-1 | -0.001 | -0.0 | -0.063 | 0.0 | 0.0 | 0.001 |
| 1-2 | 0.017 | -0.022 | -1.328 | 0.027 | 0.0 | 0.251 |
| 2-3 | 0.038 | -0.038 | -1.903 | 0.027 | -0.0 | -0.137 |
| 3-4 | 0.085 | -0.0 | -0.435 | 0.027 | -0.0 | -0.018 |
| 4-5 | 0.141 | -0.04 | -1.267 | 0.027 | -0.0 | 0.109 |
| 5-6 | 0.155 | -0.061 | -2.666 | 0.027 | -0.0 | 0.002 |
| 6-7 | 0.166 | -0.071 | -2.51 | 0.027 | -0.0 | 0.084 |
| 7-8 | 0.168 | -0.088 | -1.858 | 0.027 | 0.0 | 0.564 |
| 8-9 | 0.096 | -0.149 | -0.825 | 0.026 | 0.0 | 1.058 |
| 9-10 | 0.028 | -0.104 | 0.566 | 0.026 | 0.0 | 0.445 |
| 10-11 | 0.023 | -0.026 | 2.231 | 0.026 | 0.0 | 0.377 |
| 11-12 | 0.034 | 0.2 | 5.252 | 0.011 | 0.0 | 0.146 |
| 12-13 | -0.035 | 0.291 | 4.784 | -0.0 | 0.0 | -0.003 |

**Answer: the odometry is accurate and AMCL drifts** (observation). Wheel odometry stays within 3 cm along, 0.0 cm
across and ~1° heading of truth over the whole route (the constant +0.027 m along is one 10 Hz sample of motion between
the odometry stamp and the truth sample). AMCL's cross-track error grows on the info-desk route from 0.22 m at 5–6 m
to 0.57 m at 7–8 m, together with a heading error of +3 → +7.5°; on sofa-from-c2 it stays within 0.15 m until 11 m and
reaches 0.29 m with +5° at the end. Inference, not tested: the simulator's odometry is near-perfect (probably derived
from the chassis motion), so the drift comes from the scan update — e.g. scans taken while moving without motion
correction (warning below) pulling the filter, with a flat match peak (step 1) giving little correction.

AMCL laser model and update thresholds (running parameters, v1.5): `laser_model_type` likelihood_field,
`sigma_hit` 0.2, `z_hit` 0.5, `z_rand` 0.5, `z_max` 0.05, `z_short` 0.05, `lambda_short` 0.1,
`laser_likelihood_max_dist` 2.0, `max_beams` 360, `laser_max_range` 100.0, `laser_min_range` −1.0, `do_beamskip` false;
`update_min_d` 0.25 m, `update_min_a` 0.2 rad, `resample_interval` 3, particles 500–2000, `alpha1`–`alpha5` 0.2,
`recovery_alpha_fast` / `_slow` 0.0, `pf_err` 0.05, `pf_z` 0.99, `transform_tolerance` 1.0,
DifferentialMotionModel.

Simulator warning (verbatim, at start-up):
`[Warning] [rtx.sensors.lidar.core.plugin] MotionBVH for lidar model not enabled. This will result in an incorrect point cloud without motion effects!`

Only observations; no setting changed.

## Step 5: approach re-check (Nav2 goals only, no LLM, not part of any experiment; `approach_drive.py`)

One NavigateToPose per target from the task start (teleport, AMCL initial pose = truth, costmaps cleared), to the
approach pose the agent's validator computes. Global costmap value at the approach pose (OccupancyGrid scale: 100
lethal, 99 inscribed, 1–98 inflated). Clearance: footprint at the end, truth pose. Approach points not changed.

| Task | Object | Role | Approach (x, y) | Global cost | Result | Max recoveries | Nav time (s) | End dist to box (m) | End clearance target / min (m) | Contacts |
|---|---|---|---|---|---|---|---|---|---|---|
| info-desk | `SM_InformationDesk_A_232` | L1 first go_to (E1/E2) | (-8.05, -11.05) | 96 | succeeded | 4 | 51.25 | 0.71 | 0.481 / 0.481 | 0 |
| reception-from-c2 | `SM_ReceptionInscription2` | L1 first go_to (E1/E2) | (-2.4, 0.8) | 93 | failed (208) | 19 | 37.68 | 1.34 | 1.072 / 0.036 | 0 |
| sofa-behind | `SM_Sofa9_331` | L1 first go_to (E1/E2) | (-0.35, -7.15) | 97 | succeeded | 0 | 12.02 | 0.439 | 0.226 / 0.226 | 0 |
| sofa-from-c2 | `SM_Sofa8_330` | L1 first go_to (E1/E2) | (1.75, -7.15) | 97 | succeeded | 3 | 39.37 | 0.596 | 0.39 / 0.39 | 0 |
| sofa-from-c3 | `SM_Sofa11_333` | L1 first go_to (E1/E2) | (0.0, 10.45) | 96 | succeeded | 0 | 11.3 | 0.695 | 0.553 / 0.209 | 0 |
| N1 | `SM_Sofa6_328` | answer | (-3.0, -8.2) | 97 | succeeded | 5 | 60.58 | 0.737 | 0.569 / 0.569 | 0 |
| N1 | `SM_Sofa7_329` | answer | (-4.45, -8.2) | 96 | succeeded | 6 | 72.27 | 0.767 | 0.624 / 0.624 | 0 |
| N1 | `SM_Sofa8_330` | S1 guess | (1.75, -7.15) | 97 | succeeded | 4 | 52.65 | 0.628 | 0.429 / 0.429 | 0 |
| N2 | `SM_Plant10` | answer | (-2.9, -11.2) | 93 | failed (103) | 7 | 29.3 | 3.371 | 3.113 / 0.155 | 0 |
| N2 | `SM_Plant14` | S1 guess | (-5.8, 1.4) | 97 | failed (208) | 21 | 28.7 | 0.712 | 0.508 / -0.26 | 0 |
| N3 | `SM_Sofa6_328` | answer | (-3.0, -8.2) | 97 | succeeded | 0 | 26.82 | 0.682 | 0.508 / 0.508 | 0 |
| N3 | `SM_Sofa7_329` | answer | (-5.6, -8.2) | 96 | succeeded | 1 | 33.48 | 0.633 | 0.492 / 0.492 | 0 |
| N3 | `SM_Sofa11_333` | S1 guess | (0.0, 10.45) | 96 | succeeded | 7 | 75.78 | 0.689 | 0.505 / 0.212 | 0 |
| N4 | `SM_Plant7_463` | answer | (3.1, 4.35) | 0 | succeeded | 5 | 64.48 | 0.307 | 0.138 / 0.138 | 0 |
| N4 | `SM_Plant8` | answer | (2.9, -4.65) | 87 | succeeded | 1 | 23.43 | 0.55 | 0.277 / 0.277 | 0 |
| N4 | `SM_Personenleitsystem_A_238` | S1 guess | (-3.6, -5.05) | 90 | succeeded | 12 | 118.77 | 0.485 | 0.344 / 0.344 | 0 |
| K1 | `SM_Plant7_463` | answer | (3.1, 4.35) | 84 | succeeded | 0 | 11.88 | 0.329 | 0.189 / 0.189 | 0 |
| K1 | `SM_Plant8` | answer | (3.15, -4.4) | 91 | succeeded | 1 | 24.27 | 0.566 | 0.395 / 0.395 | 0 |

- 15/18 succeeded. Failed: `reception-from-c2` → `SM_ReceptionInscription2` (208, 19 recoveries), N2 answer
  `SM_Plant10` (103, ended 3.4 m from the box), N2 S1 guess `SM_Plant14` (208, 21 recoveries, end clearance −0.26 m box
  overlap with another object).
- Every approach point but one (N4 `SM_Plant7_463`, cost 0) lies in the inflation zone of the global costmap
  (cost 84–97); none on an inscribed (99) or lethal (100) cell. No contact event in any drive.
- "succeeded" is Nav2's goal checker; the end distance to the object box is 0.31–0.77 m for successes.

