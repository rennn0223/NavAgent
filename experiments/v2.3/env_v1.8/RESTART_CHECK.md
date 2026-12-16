# Environment v1.8: Nav2 restart checks (round 14, 2026-12-16)

Change (user decision 2026-12-16 round 14, item 1; basis `experiments/v2.3/r12/STALL_DIAG.md`), in
`navagent/config/nav2_carter1.yaml` (commit 84cc91b, committed before the restart; parameter file, not `ros2 param set`):
- `xy_goal_tolerance` 0.10 → 0.15 in both the DWB controller (`FollowPath`) and the goal checker (`general_goal_checker`);
- progress checker `SimpleProgressChecker` → `PoseProgressChecker` with `required_movement_angle` 0.5 rad
  (`required_movement_radius` 0.5 m and `movement_time_allowance` 10 s unchanged).

Simulator not restarted. Model service untouched. Same procedure as v1.7: no other users or clients; parameters
exported before the stop (fingerprint `ce917dcd…` = v1.7, 22 nodes); Nav2 log saved; Nav2 restarted in tmux session
`nav` (11:48 Taiwan time, both lifecycle managers active; log line "Created progress_checker … PoseProgressChecker");
parameters exported again.

| Check | Result | Reference (v1.7) |
|---|---|---|
| a. scan / subscribers / fingerprint | 723 beams, 360.0°, 0 rear returns; scan read by amcl, collision_monitor, both costmaps; **fingerprint `43d7473e634d522c48e9afdf82c8a0374a793a3c8d377a268010469f05bda936`**, 22 nodes; only differences to v1.7: `FollowPath.xy_goal_tolerance` 0.1 → 0.15, `general_goal_checker.xy_goal_tolerance` 0.1 → 0.15, `progress_checker.plugin` → `PoseProgressChecker`, `progress_checker.required_movement_angle` (new) 0.5 (`check_a.json`, `nav2_params_v1.8.json`) | `ce917dcd…` |
| b. collider census | unchanged (simulator not restarted) | same |
| c. wall bump | 2 found events; footprint clearance at event −0.007 m, end −0.012 m | 2; −0.012 / −0.012 |
| d. rear marks (backing / facing) | beams 48 / 42; voxel columns 20 (6 off static) / 23 (11); local lethal 186 (118) / 223 (155) | 48 / 42; 19 (6) / 23 (11); 187 (119) / 219 (151) |
| e/f. costmap patches vs v1.7 | global lethal Jaccard 1.000 / 0.999 / 1.000 / 0.995; local 0.954 / 0.948 / 0.979 / 0.987 (Sofa6, Sofa4, Wall_2m5, Plant12); Plant12 off-static lethal local 5 → 5, global 6 → 6 (`compare_ef.json`) | — |

## Check g: info-desk and sofa-from-c2, 2 Nav2 drives each (P2 + retry 2; not experiment episodes)
`results/check_g_v18.jsonl`, `check_g_compare.json`.

| Route | Env | Runs | Reached | Recoveries | Time (median) | End AMCL error along / cross / heading |
|---|---|---|---|---|---|---|
| info-desk | v1.7 | 2 | 2/2 | 5, 1 | 50 s | +0.12/−0.02/−1.0°; +0.10/+0.23/+1.8° |
| | **v1.8** | 2 | 2/2 | 0, 0 | 21 s | +0.12/−0.02/−0.0°; +0.04/+0.23/+2.0° |
| sofa-from-c2 | v1.7 | 2 | 2/2 | 0, 3 | 34 s | +0.12/+0.01/−0.6°; +0.09/−0.08/−1.0° |
| | **v1.8** | 2 | 2/2 | 0, 0 | 18 s | +0.14/−0.03/−0.6°; +0.13/−0.06/−1.5° |

## Before/after: the 9 round-13 stall probes (`approach_probe.py --plan stall --trace`; Nav2 goals only, not experiment episodes)
Same starts, targets, rule (P2 + retry 2) and order as round 13 (v1.7). DWB evaluations recorded read-only
(`r12/dwb_eval_record.py`); `results/stall_analysis_v18.json`, `results/stall_compare_v17_v18.json`.

| Measure | v1.7 (round 13) | **v1.8** |
|---|---|---|
| reached | 9/9 | **9/9** |
| "Failed to make progress" in the Nav2 log over the probes | 23 | **0** (also 0 during check g; 0 in the whole v1.8 log so far) |
| recoveries (sum of per-goal max) | 31 (15, 1, 0, 0, 0, 0, 7, 3, 5) | **0** |
| drive time median / max / sum | 39.2 / 203.1 / 553.8 s | **17.8 / 18.6 / 160.5 s** |
| time after first coming within 0.2 m of the goal (AMCL), median / max | 21.8 / 184.0 s | **0.8 / 3.8 s** |
| end distance to the goal pose, AMCL, median (range) | 0.097 (0.081–0.099) m | 0.139 (0.136–0.142) m |
| end distance to the goal pose, **truth**, median (range) | 0.19 (0.12–0.32) m | **0.27 (0.21–0.36) m** |
| end distance to the target box, **truth**, median (range) | 0.55 (0.50–0.67) m | **0.65 (0.53–0.72) m** |

- The robot now stops ~0.14 m (AMCL) from the goal pose instead of ~0.10 m. With AMCL's along-track bias of about
  +0.1 m in this scene, the true end point is 0.21–0.36 m from the goal pose and 0.53–0.72 m from the box: further than
  on v1.7 by ~0.1 m, still within the 1.0 m success radius with ≥ 0.28 m margin in these 9 + 4 drives.
- Winner by AMCL distance band (DWB evaluations): 0.13–0.20 m: in-place rotation 228 / 313 (v1.7 2780 / 3034); no
  evaluations below 0.13 m (the goal checker ends the goal at 0.15 m). Rotation still wins near the goal, but the goal
  now completes before a stall can build up.

All normal → v1.8 kept.
