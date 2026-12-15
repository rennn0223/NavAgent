# Near-goal "Failed to make progress" (v1.6+), diagnosis — proposal only, no setting changed (round 12, 2026-12-15)

Data: 8 traced probes (reception ×5, info-desk ×3; `approach_probe.py --plan v16 --only reception,info-desk --trace`,
4 Hz wall-clock trace of truth and AMCL pose), matched to the 10 `Failed to make progress` lines of the Nav2 log
in the same window. Parameters from `env_v1.7/nav2_params_v1.7.json`.

## Observed (查證)
| | value at each of the 10 failures |
|---|---|
| displacement in the preceding 10 s | 0.00–0.02 m |
| rotation in the preceding 10 s | 0–1° |
| AMCL distance to the goal | 0.10–0.13 m (DWB / goal checker `xy_goal_tolerance` 0.10) |
| yaw error to goal | 12–21° (`yaw_goal_tolerance` 0.25 rad = 14.3°) |
| minimum AMCL distance before the failure (same goal) | 0.104–0.131 m — the robot never got inside 0.10 m |

Repeated failures on one goal shrink the distance by ~7 mm each (info-desk rep1: 0.131 → 0.125 → 0.118 → 0.111 → 0.104):
each recovery moves the robot a few mm, then it stalls again.

## Conclusion
- **The in-place-rotation hypothesis is refuted (查證).** The robot is fully stopped, not rotating. The progress checker
  (0.5 m in 10 s) only labels a stall that is real.
- **Mechanism (推論, not yet confirmed).** The robot stops 0–3 cm outside the 0.10 m xy tolerance, so RotateToGoal is
  not active. At standstill the dynamic window allows at most 0.125 m/s forward (acc_lim_x 2.5 × 0.05 s), and the
  goal is within 1–3 cells of the 0.05 m local costmap. Candidate: GoalDist / PathDist / PathAlign scores are
  cell-quantised, so no sampled trajectory scores better than zero velocity, and DWB keeps choosing (≈0, ≈0).
  This begins with v1.6: before v1.6 the controller had no odometry (velocity = 0 in the window), so it sampled
  around a different start.

## Proposal (no change made; each needs your approval as a parameter-file change)
1. **Confirm first.** One probe set with DWB `debug_trajectory_details: true` (log-only parameter), to read the
   critic scores at the stall.
2. **If confirmed, pick one:**
   - (a) DWB `FollowPath.xy_goal_tolerance` 0.10 → 0.15, together with `general_goal_checker.xy_goal_tolerance`
     0.15. RotateToGoal then takes over in the region where it stalls. The 1.0 m success radius is unaffected.
   - (b) Local costmap resolution 0.05 → 0.025, so the distance critics keep a gradient. This doubles costmap
     cost and changes checks d/e/f, so it is not preferred.
3. Either one is a new environment version (v1.8), followed by checks a–g. It cannot apply to the running v2.3 round.

> **Superseded (2026-12-16, round 13):** see `../r12/STALL_DIAG.md`. DWB evaluations show the controller commands slow
> in-place rotations (v = 0, w ≈ 0.05–0.16 rad/s) in this band because PathAlign penalises forward motion. "Fully
> stopped" held only for the true motion (the slow rotation is often not executed); the cell-quantisation guess above
> is not the cause.
