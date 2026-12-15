# Near-goal stall: cause and v1.8 proposal (round 13, 2026-12-16)

User decision 2026-12-16 round 13 item 1: first confirm the cause with DWB's trajectory details, using Nav2 goals only
(info-desk, Sofa8, Plant8, 3 runs each, not experiment episodes). Then only propose v1.8 (xy tolerance 0.10 → 0.15,
DWB and goal checker the same).

## What was run
- **No parameter change, no Nav2 restart.** The running controller already has `FollowPath.debug_trajectory_details:
  true` and `FollowPath.publish_evaluation: true` (running-parameter export, fingerprint `ce917dcd…`). The step
  "enable it in the parameter file, restart, revert, restart" was therefore unnecessary. Fingerprint checked before
  and after: `ce917dcd…` both times (`results/check_a_before.json`, `check_a_after.json`).
- `dwb_eval_record.py`: read-only subscriber to `/carter1/evaluation` (every trajectory DWB scored, per-critic scores)
  and `/carter1/cmd_vel_nav`.
- `approach_probe.py --plan stall --trace`: 9 runs, all reached; recoveries 15, 1, 0, 0, 0, 0, 7, 3, 5.
- `stall_analysis.py` → `results/stall_analysis.json`: 10 982 evaluations and 23 "Failed to make progress" events
  joined by wall time with the 4 Hz AMCL trace.

## Result (查證)

**1. DWB's winning trajectory by AMCL distance to the goal:**

| Distance to goal | Evaluations | In-place rotation wins | Forward wins |
|---|---|---|---|
| < 0.10 m (inside xy tolerance; RotateToGoal active) | 498 | 497 | 1 |
| 0.10–0.13 m | 3736 | **3660 (98%)** | 76 |
| 0.13–0.20 m | 3034 | **2780 (92%)** | 254 |
| 0.20–0.50 m | 491 | 0 | 491 |
| > 0.50 m | 2223 | 158 | 2065 |

**2. Why forward loses.** In the last evaluation before each failure, the best forward trajectory (v = 0.095 m/s, the
smallest forward sample) loses to the best rotation by 0.04–0.20 in total score (median per failure).
- The decisive term is **PathAlign**: weighted 2.4–3.2 for forward, 0 for rotation.
- GoalAlign improves only 0.6–1.2 for forward; BaseObstacle is equal ±0.1.

  Example, info-desk: rotation 7.48 (BaseObstacle 4.48, GoalAlign 1.2, GoalDist 1.8) vs forward 7.56 (BaseObstacle
  4.56, GoalAlign 0.6, PathAlign 2.4).

  PathAlign measures a point `forward_point_distance` = 0.1 m ahead of the robot against the global path. Near the
  end of the path that point lies past the path's end, so moving forward is penalised. DWB turns PathAlign off only
  within 0.1 m of the goal (`dwb_critics/path_align.hpp`: "when the robot is near the end of the path, the scale of
  this critic is set to zero"), which is the same 0.1 m as the xy tolerance. So between 0.10 m and about 0.20 m
  neither RotateToGoal nor a zero-scaled PathAlign is in effect.

**3. What the robot does in the 10 s before each failure (23 failures, AMCL distance 0.095–0.145 m):**
- Controller command: v = 0 in every window. |w| median 0.053 rad/s (15 failures), 0.158 rad/s (7), 0.368 rad/s (1).
- **With w = 0.053 rad/s, 10 of 15 windows show no true rotation at all (0.0–0.3°, no sign flip)**, although
  10 s × 0.053 rad/s = 30°. The other 5 rotate 22–42°, 4 of them with 7–11 sign flips.
- With w = 0.158 rad/s, the sign flips 10–19 times in 10 s (Oscillation critic), true rotation 7–45°.
- Displacement is ≤ 0.02 m in every window, so the progress checker (0.5 m in 10 s) fails.

## Conclusion
- **Cause (查證):** in the band from 0.10 m to about 0.20 m from the goal, DWB's PathAlign penalises every forward
  trajectory more than any rotation gains, so DWB commands only slow in-place rotations. The rotations either do not
  happen or flip direction, the robot does not get inside 0.10 m, and the progress checker fires.
- **The earlier "full stop" reading was half right.** Round 12 said the robot was fully stopped, from the truth trace
  (rotation 0–1°). The controller is in fact commanding slow rotation (v = 0, w ≈ 0.05 rad/s); the truth trace just
  shows that the robot often does not execute it.
- **推論 (not verified):** the 0.05 rad/s command is not executed because of the simulated base. The velocity smoother
  has `deadband_velocity` 0, so it is not a smoother deadband. Only the controller output was recorded, not the
  smoothed command or the wheel command.
- One failure (info-desk rep1, 0.095 m) happened **inside** the tolerance while RotateToGoal turned the robot 108° at
  0.37 rad/s. That is the in-place-rotation case the progress checker cannot see (displacement only).

## v1.8 proposal (not applied; awaiting approval)
- `controller_server` `FollowPath.xy_goal_tolerance` 0.10 → **0.15**, and `general_goal_checker.xy_goal_tolerance`
  0.10 → **0.15** (stateful stays true).
- **Expected effect (推論):**
  - 22 of the 23 stalls (0.095–0.145 m) would be inside the new tolerance, so RotateToGoal takes over instead of the
    rotation-vs-PathAlign tie.
  - Stalls between 0.15 and 0.20 m remain possible: 0.13–0.20 m was also rotation-dominated, but no failure in this
    data occurred beyond 0.145 m.
  - The 1.0 m success radius is unaffected.
  - Approach poses end up to 5 cm farther from the target (still inside the 0.5 m approach distance + 0.15).
- **Not covered by v1.8.** The rotation-inside-tolerance case (1 of 23): if RotateToGoal needs more than 10 s, the
  progress checker still fires. Option, not part of v1.8 unless approved:
  `progress_checker.plugin: nav2_controller::PoseProgressChecker` with `required_movement_angle` 0.5 rad.
- **Alternative to v1.8, not recommended now:** raise PathAlign / GoalAlign `forward_point_distance` to 0.2 m. This
  changes the critics along the whole route, not only at the goal.
- **Procedure if approved:** edit the parameter file, restart Nav2 once (no `ros2 param set`), run checks a–g, record
  the new fingerprint and environment version 1.8 (`run_m1.py`, `run_v23.sh` defaults, tests), then the same 9-run
  stall probe for before/after comparison.
