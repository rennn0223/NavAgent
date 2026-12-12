# v2.1 plan: stages and decisions

Source: the user's implementation prompt and replies (2026-12-12). Stage 1 is in progress. This file records the decisions so later stages follow them.

## Rules for every stage
- **Conditions under change control.** Anything that changes an experiment condition needs the user's approval first:
  - map, keepout, approach algorithm, object boxes
  - task set, sampling parameters, prompt, tool definitions, success criterion
  
  After a change, bump the environment/condition version and record it in `experiments/CONDITIONS.md`.
- **Pre-registration.** Freeze the task set and expected answers, with SHA-256, before the formal runs. Never edit them after seeing results.
- **Truth access.** Simulator truth is only for scoring and the labelled oracle condition. A static test and a run-time test check this.
- **Testing and reruns.** Every fix gets a regression test (offline where possible). Failed episodes are never retried automatically.
- **Physical car.** The user approves every motion command. Stages 1–5 are simulation only.
- **End of each stage.**
  - Write `experiments/<stage>/REPORT.md`: raw counts, per-episode table, failure classes, diff from the previous version.
  - Commit, then stop and report. Report numbers and observations only; the user draws the conclusions.
- **Report format (all stages).**
  - Wilson 95% CI on every success and false-arrival rate.
  - Report two things separately: whether the semantic choice was correct (the object the agent finally chose) and whether the robot arrived (truth within 1 m).

## Stage 1 decisions (environment v1.1)
1. **Keepout.**
   - Seal the whole elevator / emergency-exit door opening; treat the door as closed.
   - Seal the gaps between all rope barriers in the lobby.
   - Also check the whole map with one rule: passages narrower than the robot width plus margin, and places that are free on the map but blocked in the scene. List them for the user to decide; do not seal them yet.
2. **Approach (docking pose).**
   - Global-costmap cost must be < 128.
   - Search radius at most 2.0 m. If nothing is found, return an error code; do not retry with a looser threshold.
   - The docking pose is at most 0.9 m from the object box.
3. **Success criterion.** Shortest distance from the robot's true position to the true object box is ≤ 1 m. The agent's `done` check uses the same definition against its estimated box.
   - Checked 2026-12-12: this is already how scoring works (`MemoryObject.dist` measures to the box). No change, no rescoring.
4. **Object boxes are rectangles.**
   - Long side: median measured width, clamped to 0.4–3.0 m, perpendicular to the main viewing direction.
   - Short side: spread of the depth points if measurable, otherwise 0.6 m.
   - The snapshot records `size_source` and the source of each side.
5. **STUCK.**
   - Triggers:
     - Navigation is active and the robot moved < 0.15 m in 30 sim-s.
     - Or 3 consecutive goals failed and the robot did not move.
   - Time spent inside the agent's `wait` does not count.
   - Log the position, the current goal, and the Nav2 errors.
6. **M1/M2 rerun.** Use the m1 toolset, 3 trials per task.
7. **Failure classes** (`classify.py`).
   - `DECISION`: the correct object is in memory, but the agent chose another one or gave up.
   - `PERCEPTION`: the correct object is not in memory, or it is mislabelled.
   - `LOCALIZATION`, `NAVIGATION` (includes STUCK), `TIMEOUT`.
   - `FALSE_ARRIVAL`: counted separately; it can overlap the other classes.
   - `NEEDS_REVIEW`: cases the rules cannot classify.
8. **Sampling** also logs the AMCL estimated pose.

## Stage 2: sensors and localisation fallback
- **Localisation and sensors.**
  - A: prebuilt map + AMCL.
  - B: slam_toolbox (lidar).
  - C: odometry only; a rolling-window global costmap in `odom`.
- **Depth-only obstacles:** depthimage_to_laserscan. Visual SLAM and nvblox come last; propose them first, the user decides.
- **Report.**
  - Report decision accuracy and navigation success separately.
  - Show that the LLM interface is unchanged: same hash for the prompt and tool definitions.
  - This is the difference from NavFoM / X-Nav: they train a cross-embodiment policy; we keep the LLM interface fixed and change the Nav2 configuration.

## Stage 3: task set (draft first, then the user reviews)
- **Size and inputs.**
  - L1–L5, 5–6 tasks per level, with targets spread across the map.
  - Inputs in both Chinese and English.
  - Per task: target IDs, acceptable alternatives, level, whether exploration is needed, expected behaviour.
- **Absent-object tasks.** 1–2 per level. Score them on two errors:
  - `FALSE_ARRIVAL`: the agent claims arrival.
  - `PREMATURE_GIVE_UP`: on tasks where the target does exist, the agent gives up. Based on VLN-NF (arXiv 2604.10533).
- **Success on absent-object tasks:** the agent gives up only after exploring, or after confirming the object is not in memory. Giving up without enough exploration counts as `PREMATURE_GIVE_UP`.
- The M3 dev set (`tasks_m3.json`) must not appear in the formal set.
- Write the draft to `experiments/tasks/DRAFT.md` and stop for review.

## Stage 4: M3 ablations
- **Setup:** finalised task set, environment v1.1, localisation A.
- **Conditions:** full (camera memory), no verify, no explore, full (oracle memory).
- **Runs:** 3 trials each, shuffled order, seed recorded.
- **Metrics:**
  - Per level: success with counts and CI, pass^3.
  - False arrivals, stopped-waiting fraction, median wall time, LLM calls.
  - Failure classes.
  - Paired differences between conditions.
- **Component dependencies.** Mark how the components depend on each other (e.g. objects found by explore are checked by verify), following "When Engineering Outruns Intelligence" (arXiv 2507.20021). Propose a "no verify + no explore" condition, but do not run it before the user agrees.

## Stage 5: latency injection
- Inject latency at 1×, 2×, 4×, and log the actual latency each time.
- Compare against stop-and-wait baselines: B2 **and** a synchronous-wait v2.
- Plot success, wall time and stopped-waiting fraction against latency.
- Log staleness:
  - age (s) of the memory and pose the LLM saw at each decision
  - in `go_to`, the distance between the pose at decision time and the pose when the goal was sent
- Reference: Slow Brain, Fast Planner (arXiv 2606.20458).

## Stage 6: paradigm comparison (fair)
- **Paradigms:** fixed-action vision nav, B2, v2, on L1–L2.
- **Fairness:**
  - All three use the same model and sensor inputs; B2 can also get the object detections.
  - Record B2's tuning budget.
  - Same episode time limit for all.
- **Rule-based no-LLM baseline:**
  - Keyword / synonym table maps the instruction to a class.
  - Pick the nearest matching object in memory, through the same validator, then Nav2.
  - Simple frontier exploration for L5.
  - L3 fails honestly; no special cases.

## Docs
`docs/RELATED_WORK.md`: 3–5 lines per paper. Read each original and mark any paper not read as "未讀原文".
- Semantic Autonomy Framework (2605.02525)
- When Engineering Outruns Intelligence (2507.20021)
- Slow Brain Fast Planner (2606.20458)
- TIC-VLA (ICML 2026)
- SAGE-Nav
- VLN-NF (2604.10533)
- NavFoM (ICLR 2026)
- X-Nav
- OpenGo (2604.01708)
- RobotSkills

## Later (prepare only)
- **M4 Ackermann:**
  - Smac Hybrid-A* with a minimum turning radius, and an Ackermann controller.
  - The in-place turns in explore and verify need a feasible replacement.
  - The LLM interface must have the same hash.
- **Physical AMR demo:** the most robust of modes A/B/C, with the user's approval before every motion.
