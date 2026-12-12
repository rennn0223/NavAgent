# Experiment conditions and versions

Every change to an experiment condition is listed here with its version, and the user approves it first.
Experiment conditions are:
- map and keepout
- approach algorithm
- object boxes
- task set
- sampling parameters
- prompt and tool definitions
- success criterion

Run manifests record the versions and file hashes they used. "Approved" means the user's decision in the conversation of the given date.

## Environment

### v1.0 (M1, M2, M3 development runs up to 2026-12-12)
- **Scene and map:** Isaac Sim Office scene, carter1. Nav2 uses the stock `carter_office_navigation` map, `navagent/config/nav2_carter1.yaml`, and no costmap filters.
- **Goal validator** (`navagent/goals.py`):
  - Checks the static map only.
  - Approach pose: a cell 0.3–0.5 m from the object box, nearest ring first (0.1 m bands), then nearest to the robot; it must pass the static clearance checks.
- **Camera-memory boxes:** a 0.4 m square centred on the fused near-surface point.
- **No STUCK outcome:** a pinned robot runs until the turn limit.

### v1.1 (approved 2026-12-12; first used by the v2.1 baseline runs)
1. **Keepout zones** (`navagent/config/maps/keepout_v1.1.{png,yaml,json}`, made by `experiments/nav2_agent/make_keepout.py` from the scene's object boxes).
   - **What is sealed:**
     - The whole elevator-hall emergency-exit door opening at x = −6.0, y −12…−9 (BP_PanicDoor5); the door counts as closed.
     - Every rope barrier: its box, plus every gap between it and another obstacle narrower than robot width + 2 × 0.10 m = 0.70 m. The user's rule named the lobby; the one pair outside it, at (−10.5, −26.6), was added under the same rule.
     - From the whole-map audit (the user left the choice to Claude, 2026-12-12):
       - the two other emergency-exit doors of the same type, at x = −15 and x = −18 (y −12…−9);
       - the closed corridor-end door around (−10.0, 55.6).
     - The other audit regions stay open: doors that are open in the camera images, areas the robot has already driven through, and 0.7–0.9 m dead-end gaps along the window wall.
   - **Where it applies:**
     - Nav2's global and local costmaps, through a `KeepoutFilter` (`carter1_nav.launch.xml` starts the mask and filter-info servers; `keepout:=False` gives v1.0).
     - The goal validator's static map (`Grid.with_keepout`).
   - **Check:** every run checks that the live costmap is lethal at the sealed door before it starts.
2. **Approach pose** (`GoalValidator.approach` with the live Nav2 global costmap).
   - **Candidates:** 0.3–0.5 m from the object box and ≤ 2.0 m from its centre.
   - **Checks on each candidate:**
     - static checks (map + keepout);
     - global-costmap cost < 253 (OccupancyGrid value ≤ 98) at base_link and at the body centre;
     - connected to the robot through such cells.
   - **Choice:** nearest 0.1 m ring to the box, then shortest path from the robot (8-connected search distance), then lowest cost.
     - The user first chose lowest-cost-first. In smoke run `20261212T145853Z_cc1b4184` that picked pockets on the far side of the object: the robot had to turn in place, its 0.6 m rear overhang hit the object, and both tasks went STUCK.
     - The ordering was changed with the user's approval.
   - **When nothing qualifies:** NO_APPROACH (no candidate) or NOT_REACHABLE. Limits are never loosened.
   - **Why these limits:** the user first chose cost < 128 and at most 0.9 m. Both were changed after measurement.
     - < 128 → < 253: with this costmap's inflation (radius 1.0 m, scaling 0.3) every cell within 1 m of an obstacle costs ≥ ~205.
     - 0.9 m → 0.5 m: lowest-cost-first would then pick the farthest ring.
3. **Camera-memory boxes** (`navagent/mapping.py`).
   - **Shape:** an axis-aligned rectangle whose near edge passes through the fused near-surface point.
   - **Long side:** median measured width, perpendicular to the main viewing direction.
   - **Short side:** median depth spread (75th − 10th percentile of the box's central depths), extending away from the camera; 0.6 m if not measured.
   - **Limits:** each side is clamped to 0.4–3.0 m; the width is 0.4 m if never measured.
   - **Snapshot:** objects record `size_source`, `width_source`, `depth_source`, `view_deg`.
   - **Alignment:** the viewing direction is snapped to the nearest map axis, because memory boxes are axis-aligned.
4. **STUCK** (`navagent/stuck.py`, in the agent).
   - **Rule 1:** navigation active for 30 sim-s, `wait` included, with < 0.15 m displacement.
   - **Rule 2:** 3 failed goals in a row without moving 0.15 m.
   - **Effect:** the episode ends with status STUCK. The log records the reason, pose, target, goal and Nav2's last error.
5. **Sampling** also logs the AMCL estimate (`ex`, `ey`) at 10 Hz.

## Success criterion
Status DONE, and the shortest distance from the robot's true position (base_link) to the true box of any object of the target class is ≤ 1.0 m. The agent's `done` check uses the same definition against its own estimated pose and memory box.

The user asked on 2026-12-12 whether the distance was measured to the centre or to the box: it was already measured to the box (`MemoryObject.dist`), so nothing changed and old runs need no rescoring.

## Failure classes (v2.1, `experiments/nav2_agent/classify.py`)
DECISION, PERCEPTION, LOCALIZATION, NAVIGATION (includes STUCK), TIMEOUT, NEEDS_REVIEW. FALSE_ARRIVAL is counted on its own. The rules are in the module docstring. The semantic choice and arrival are reported separately, with Wilson 95% intervals.

## Task sets
| File | Version | Status |
|---|---|---|
| `experiments/nav2_agent/tasks_m1.json` | 0.1.0 | L1, 6 tasks; used for M1/M2 and the v2.1 baselines |
| `experiments/nav2_agent/tasks_m3.json` | 0.1.0 | M3 development set only; must not appear in the formal set |
