# E3: v2.3 baseline under the final conditions: predictions (user decision 2026-12-15 round 11, step 2)

Committed and hashed (`PREDICTIONS_E3.sha256`) before the first E3 episode. Predictions are the user's; definitions
follow `experiments/v2.3/env_v1.4/PREDICTIONS_E1_E2.md` and `experiments/v2.2/REPORT.md` unless stated here.

## Conditions
- **Environment v1.7** (`experiments/CONDITIONS.md`): v1.5 + controller_server odometry (`chassis/odom`, v1.6) + AMCL
  alpha1–4 0.05 (v1.7). Nav2 running-parameter fingerprint `ce917dcd14adccbca52b23c5cef4875508ae29a81904c749c8acfbac00349cba`.
  Simulator: round 10 session (`--contacts`), not restarted.
- Agent: m1n 0.3.0 + F2, `--unstick`, `--reset-mode converge-sim`, `--arrival-poll`, memory v2.1,
  **`--approach-sort path-binned --approach-retry 2`** (P2 + retry 2), `--contacts` (measurement only).
- Tasks: the 5 m1 tasks (`tasks_m1.json`): main 4 = sofa-behind, reception-from-c2, sofa-from-c2, sofa-from-c3;
  info-desk reported separately. No N/K tasks.
- Cells: S0, S1-v2.2, S1g-v2.2 × L = 4 s × 3 repetitions = 9 cells × 5 tasks = **45 episodes**
  (`experiments/v2.3/env_v1.7/run_e3.sh`). Order: repetitions 1..3, group order rotated by repetition
  (rep 1 S0, S1, S1g; rep 2 S1, S1g, S0; rep 3 S1g, S0, S1). One directory per cell.
- Stop rules as before: the runner's exit code, a Python traceback or a `check_run.py` failure (now also checking
  environment 1.7, the fingerprint above, contacts on and approach `path-binned:2`) stops the run for a report; at most
  one retry of a cell. R1 / R2 are recorded only.

## Predictions
| # | Prediction | Measure |
|---|---|---|
| P1 | main 4 tasks: success **≥ 11/12** and 謊報 **≤ 1** in each group (S0, S1-v2.2, S1g-v2.2) | `success`; false arrival from `classify.py` |
| P2 | S1-v2.2 first goal = S0 majority first goal (same task) **≥ 11/12** (main 4 tasks) | first `go_to` id, as in E1 P3; S0 majority over the 3 E3 S0 episodes of the task, ties broken by the L1 S0 choice (`PREDICTIONS_v2.2.md`) |
| P3 | deviation (first go_to ≠ instruction-pose expected choice; `analyze_v22.py`) **= 0** in each group (main 4 tasks, 12 each) | |
| P4 | info-desk final AMCL cross-track error, median over its 9 episodes (all groups) **< 0.56 m** (E1, v1.5: 0.52–0.57 per cell, 0.556 S0 L4) | absolute cross-track component of (estimate − truth) at the episode end, across the direction of the last 1 m of the true path (`analyze_v14.along_cross`) |
| P5 | episodes in which the robot's **true** distance to the arrived-at object's box exceeds 1.0 m at an arrival **= 0** (all 45 episodes) | every arrival event (SUCCEEDED or ARRIVED_BY_PROXIMITY, adopted `spec_arrival` included); robot truth position vs the object box |
| P6 | contact episodes: S1-v2.2 **≤** S0 (15 episodes each, all 5 tasks) | contact episode = any contact pair with `max_impulse > 0` or `min_separation <= 0` (CONDITIONS.md, round 11); `contacts.episode_class` over the episode's sim-time window |

Recorded, not predicted: blocking wait share and episode time per group (L = 4 base for the v2.3 predictions), S1g
values for P2 / P6, near-contact episodes, minimum clearance, 外框重疊, along-track and heading error, retries used,
recoveries, STUCK, info-desk success.

## Notes
- E3 differs from E2 (v1.5) in three things at once: controller odometry (v1.6), AMCL alpha (v1.7) and the approach
  rule (P2 + retry 2). Differences cannot be attributed to any one of them.
- v1.6 pure-navigation probes (`experiments/v2.3/env_v1.6/RESTART_CHECK.md`) showed more progress-checker recoveries
  near some goals than v1.5; P1 is kept as the user set it.
