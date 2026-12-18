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

### v1.2 (approved 2026-12-13; the environment of v1.1 plus an agent-side arrival rule)
The map, keepout, approach algorithm and Nav2 parameters are unchanged from v1.1. Run manifests record `agent.arrival` and `agent.result_format_sha256`.

1. **Arrival by proximity** (`navagent/stuck.py` `ProximityArrival`, both toolsets):
   - **Trigger:** a navigation goal is active, the robot has moved < 0.05 m for 5 s of simulated time, and the estimated pose (AMCL) is ≤ 0.6 m from the target object's memory box.
   - **Effect:** the agent cancels the Nav2 goal and treats the drive as arrived.
   - **Sampling:** the rule is checked after every LLM call, after every tool, and once per second inside `wait`. A robot that stops while the LLM is thinking is detected only after that call. The classifier reports how long the robot really stood still before each such arrival.
   - **Farther stalls** (> 0.6 m) still end as STUCK after 30 s (v1.1 rule 1).
   - **What the LLM sees:** a Nav2 `SUCCEEDED` and an `ARRIVED_BY_PROXIMITY` return the same wait result, `{"drive": "succeeded", "target", "distance_to_target_m"}`. The difference is only logged (`arrival` events: `how`).
2. **The m3-only `CLOSE_ENOUGH` rule is removed.** It required no stillness and added `"note": "stopped close to the target"`. That note is gone, so the m3 result format changed; only M3 development runs used it.
3. **Tool-result formats** (`navagent/agent.py` `RESULT_FORMAT`, SHA-256 of its JSON):

   | Toolset | Before v1.2 | v1.2 |
   |---|---|---|
   | m1 | `9988b606…` (format unchanged; a proximity arrival now reads `succeeded`) | `9988b6067f9c3bd61b34dbb42536a36024416b2fa7530119e09f5eace4ec2ff9` |
   | m3 | `38dcdb21…` (with the note) | `2c6615a4b103b331d58931f4e18e363e9b422049fa36692858fce0812e36acb2` |

   The system prompts are unchanged (m1 `17c9d75d…`, m3 `6fe7e17e…`).
4. **Live VLM perception is off during M1/M2 runs.**
   - Running it at the same time slowed the simulation to about 0.2× real time.
   - The v1.1 and v1.2 baselines ran without it, so their memory comes only from the offline snapshot.
   - The resource use with it on and off is measured in `experiments/v2.1_stage1b/REPORT.md`.
5. **Measurement only; the agent's behaviour does not change:**
   - The LLM client streams its replies so the time to first token can be measured. The content is unchanged and reasoning deltas are dropped.
   - Each LLM decision gets a `decision` event with timestamps and staleness (B-2).
   - Each run directory gets `resources.jsonl` from the separate monitor `experiments/tools/resmon.py` (B-1).

### v1.3 (approved 2026-12-13; v1.2 with the elevator-lobby map fixed)
The keepout mask (v1.1), approach algorithm, Nav2 parameters, arrival rule (v1.2), prompts and tool formats are unchanged. Only the static map changes.
1. **Map** `navagent/config/maps/office_v1.3.{png,yaml}`: the stock `carter_office_navigation` map with two lobby errors fixed. It is made by `experiments/v1.3_map/make_map.py` from lidar scans with the simulator truth pose (environment authoring, like the keepout mask). Details are in `experiments/v1.3_map/map_changes.json` and REPORT.md.
   - **Box A** (x −15.6..−14.85, y −5.3..−0.7): the two elevator-door openings at x ≈ −15 were free in the map. They are now closed where the lidar sees the doors (88 cells → occupied).
   - **Box B** (x −15.6..−14.85, y −9.05..−6.05): a 0.45 m recess drawn solid is opened up to the surface the lidar sees, x ≈ −15.37 (440 cells → free).
   - No cell outside the two boxes changed (checked when the map is made). The size and origin are unchanged, so the v1.1 keepout mask still aligns.
2. **Launch:** `carter1_nav.launch.xml` loads the v1.3 map by default. `map:=<stock yaml>` gives v1.2.
3. **Runner check:** `run_m1.py` / `run_m3.py` refuse to start unless Nav2's `/carter1/map` equals `office_v1.3` cell for cell (`same_map`). The manifest records `environment.version = 1.3`, `condition_version = 1.3`, and the map's file hashes.
4. **Camera memory:** the M2 baseline keeps the v1.2 snapshot (`memory_vlm_t0_h5_est_v1.1.json`), so only the map changes. That snapshot was built with AMCL poses on the old map.

### v1.4 (approved 2026-12-14 round 5; v1.3 with a 360° scan; restarted 2026-12-14 ~20:00 Taiwan time)
Map, keepout, approach, Nav2 parameter file, arrival rule, prompts and tool formats are unchanged. Only the scan sector changes.
1. **Scan** (`navagent/config/carter1_robot_v1.4.launch.xml`, option R1): the stock robot launch with `pointcloud_to_laserscan`
   angle ±1.5708 → **±3.14159** (723 beams). AMCL, both costmaps and collision_monitor read `/carter1/scan`, so all get 360°.
   `carter1_nav.launch.xml` includes it via `robot_launch:=`; the stock launch gives v1.3.
2. **Running-parameter fingerprint** `a05d6a43d6032ab6ac3ba3a669e2374b904ad952918f86294895ac2d7a98ba20`
   (v1.3: `ba281405…`); the only differences are the two angles (`experiments/v2.3/env_v1.4/nav2_params_v1.4.json`).
3. **Runner check:** `run_m1.py` refuses to start unless `/carter1/scan` covers ≥ 359°; manifest `environment.version = 1.4`,
   `condition_version = 1.4`, robot launch SHA, `scan_sector_deg`. `check_run` takes `EXPECT_ENV=1.4` and `EXPECT_FP`.
4. **Simulator** started with `--contacts` (measurement only; contact events are evaluation data, never shown to the agent).
5. Not directly comparable with v1.3 and earlier: anything that depends on localization or the costmap
   (`experiments/v2.3/SENSING_A_20261214.md` A6). Start commands: `experiments/v2.3/env_v1.4/STARTUP.md`.

### v1.5 (approved 2026-12-14 round 7; v1.4 with the local costmap layer order fixed; Nav2 restarted 23:16 Taiwan time)
Simulator not restarted (same session as v1.4 round 6, `--contacts`). Only the local costmap plugin order changes.
1. **Local costmap** (`navagent/config/nav2_carter1.yaml`): `[front_3d_lidar_layer, front_2d_lidar_layer,
   back_2d_lidar_layer, inflation_layer, static_map_layer]` → **`[static_map_layer, front_3d_lidar_layer,
   front_2d_lidar_layer, back_2d_lidar_layer, inflation_layer]`**. Reason (round 6 check d): with the static layer last
   (`use_maximum: False`, rolling window) it overwrote the master grid, so v1.0–v1.4 local costmaps showed **no scan
   marks off the static map and no inflation at all**; only static cells and keepout. Global costmap (static, obstacle,
   inflation) unchanged.
2. **Running-parameter fingerprint** `8767e3a0560923c0f31822c420a89c9a9fda583669e427470b1ff063191af586`
   (v1.4: `a05d6a43…`); the only difference is that plugin list (`experiments/v2.3/env_v1.5/nav2_params_v1.5.json`).
3. Runner: manifest `environment.version = 1.5`, `condition_version = 1.5`; `check_run` takes `EXPECT_ENV=1.5`.
4. Not directly comparable with v1.4 and earlier for anything that depends on the local costmap (controller, STUCK,
   clearance). Checks a–f: `experiments/v2.3/env_v1.5/RESTART_CHECK.md`.

### Gate 1 scope of the m1 result (user decision 2026-12-14 round 7, item 2)
v2.3 uses m1n in all three groups. The m1 prompt failed Gate 1 on the v2 set (relation instructions; 9/110 flagged,
`experiments/gate1/README.md`); **the m1 Gate 1 result applies to non-relation instructions only** (v0 set, L1 tasks).

### Runner checks and time base (2026-12-13; measurement-side, the agent's behaviour does not change)
1. **Nav2 health check before every episode** (`navagent/health.py`, `RosNav.health_probe`):
   - The 3 lifecycle managers report `is_active`, and 12 core nodes are in state `active`.
   - Nav2 accepts a test goal at the current estimated pose and acknowledges its cancel, each within 5 s.
   - On failure the run stops: `HEALTH_FAILED.json`, exit code 3, `stopped_by_health_check` in `summary.json`.
2. **Every time metric in both wall and sim time** (`experiments/nav2_agent/timing.py`), with the episode's mean sim rate.
   - A fraction is flagged when its two values differ by > 0.05.
   - A duration ≥ 1 s is flagged when its local sim rate differs from the episode mean by > 20%.
3. **Model server set in one place**: `--endpoint` or `NAVAGENT_LLM_ENDPOINT` (default `http://127.0.0.1:8001/v1`).
   - Each reply's served model is in the `decision` events (`model_served`).
   - The counts per client are in `summary.json` (`llm_served`, `verifier_served`).

### Sim-time latency control (user decision 2026-12-13)
On this single machine, the simulator and the LLM share the GB10 GPU, so the simulation rate changes while the LLM generates (0.72x -> 0.18x). Latency experiments therefore fix the LLM latency in SIMULATED time:
- `run_m1.py --target-latency L` (fixed), or `--target-latency-dist experiments/v2.1_stage2/b3a_latency_dist.json --target-latency-model {q35_4b|qwen4|q35_27b} --target-latency-seed N`. The latter draws L per call from that model's B-3a completion times (simulator stopped, 141 values).
- The clock starts when the request is sent (simulator clock, `/clock`). The real reply is held until the simulator clock has advanced L, then given to the agent (`navagent/latency.py`, `TargetLatencyLLM`).
- If the simulator clock passed L before the reply arrived, the call is an **overrun**. The reply is released at once, and the overrun count and excess are reported.
- Each `decision` event records `latency_control`: target L, sim-time latency, wall-time latency, the LLM's own sim and wall time, hold time, and the overrun flag and excess. Episode and run summaries give counts and medians (`latency_control`). The manifest records the mode, source file and hash, and the seed.
- Off by default. It cannot be combined with `--inject-delay`.
- All timing results obtained this way are single-machine results with a varying simulation rate. Cross-machine validation is future work (`docs/PLAN_sim_to_5090.md`).

### Stop-share definition (fixed in advance from the experiment after B-3b; user decision 2026-12-13)
- **Stopped** = a 10 Hz sample interval with |v| < 0.05 m/s and |w| < 0.05 rad/s (`experiments/nav2_agent/timing.py` `still`).
- **Stop share of an episode** = stopped time ÷ episode length (first to last sample). It is computed in both simulated time (primary for runs with sim-time latency control) and wall time.
- **Two episode sets are always reported:**
  1. **all episodes**;
  2. **episodes with at least one valid action**: at least one LLM reply passed the tool contract (a `decision` event with a non-null `tool`). This excludes episodes that end in CONTRACT_ERROR before any action, where the robot never moves.
- **Mean and median are both reported** for each set. The model-screening threshold (gate 1, `docs/MODEL_PREDICTION.md`) is derived with the mean.
- The breakdown into LLM / proximity-arrival / Nav2-pause / other stops (`experiments/v2.1_stage3/stop_breakdown.py`) is reported with it.
- B-3b was analysed both ways **after the fact**; the second set and the means were not pre-registered there.

### B main metric: blocking wait share (fixed in advance from the next experiment; user decision 2026-12-13)
LLM-stopped time (robot still while the LLM generates) is split by episode phase (`experiments/v2.1_stage3/upper_bound.py`):
(a) **start**: before the first navigation goal is sent; (b) **mid**: from the first goal to the last arrival event;
(c) **end**: after the last arrival event (SUCCEEDED or ARRIVED_BY_PROXIMITY) to the episode end.
- **Blocking wait share** = ((a) + (b)) ÷ episode length. **This is B's main metric.**
- **Post-arrival confirmation delay** = (c), reported separately in seconds and as a share. It is NOT counted in the blocking wait share.
- The **total stop share** (above) is still reported, for comparison.
- All three follow the stop-share rules above: sim time primary with wall time alongside; all episodes and episodes with >= 1 valid action; mean and median.
- B-3b was recomputed with these definitions **after the fact** (`experiments/v2.1_stage4/CANDIDATES.md`).
- **Speculation runs (S1/S1g, fixed before they ran; `experiments/v2.1_stage4/PREDICTIONS.md`):**
  - The first navigation goal is the earlier of `goal` and `spec_goal`.
  - Arrival events are the `arrival` events plus the `spec_arrival` of a speculative goal that the LLM later adopted (`spec_adopted`).
  - A `spec_arrival` that the LLM later replaced (`retarget`) is not an arrival.
- **Unattended-sweep stop rules (`experiments/v2.1_stage4/watch_sweep.py`):** R1 S1 success < S0 − 2 or false arrivals > S0 + 1 at the same L; R3 an error the rules do not cover.
  - R2 was revised by the user on 2026-12-13, after the S0 L = 1 s cell and before the first S1 cell finished: stop if the blocking wait share differs from its point prediction by more than 0.10 (absolute). The earlier rule (any predicted quantity off by a factor > 2) is withdrawn.
  - This revision changes only when the sweep stops. Whether a prediction held is still judged against `PREDICTIONS.md`, and misses are reported as they are.
  - **R1 stop at L = 4 s and resume** (user decision 2026-12-13):
    - On 2026-12-13 21:29, R1 stopped the sweep after the L = 4 s cells: success S1 14 vs S0 17; false arrivals 3 vs 1. Diagnosis: `experiments/v2.1_stage4/STOP_L4.md`.
    - After manual review, the user decided to resume with conditions unchanged (`resume_sweep.sh`: L = 8 s S1 and S0, then the S1g smoke test).
    - For the rest of this sweep R1 only records (`watch_sweep.py --r1-log-only`) and does not stop. R2 and R3 still stop.
    - The L = 4 s violation of the success limit is reported as it is.
  - **R2 stop at L = 8 s S1 and resume** (user decision 2026-12-13):
    - On 2026-12-13 22:17, R2 stopped the sweep: blocking 0.249 vs predicted 0.128.
    - Cause: arrival-detection lag. Proximity arrival is evaluated only on agent ticks, and there are none during LLM calls (`experiments/v2.1_stage4/STOP_L8.md`).
    - Before resuming, the runner was fixed to exit on SIGTERM and stop its resource monitor (infrastructure, no condition change).
    - The sweep then resumed with conditions unchanged (L = 8 s S0, then the S1g smoke test). For the rest of this sweep R1 and R2 only record (`--r1-log-only --r2-log-only`); R3 (errors the rules do not cover) still stops.
  - **Isaac Sim version record** (user request 2026-12-13):
    - The install `~/isaacsim-5.1.0` (symlink to `~/gp25/isaacsim-5.1.0`) holds **Isaac Sim 6.2.0-rc.14** (`VERSION` 6.2.0-rc.14+release.52805.02189a84.gl, Kit 110.4.0). It was upgraded in place on 2026-11-17; the 5.1.0-rc.19 install is kept at `~/gp25/cache/backups/isaacsim-5.1.0-before-6.2.0-20261117`. The directory name is not the version.
    - L1 manifests and logs did not record the Isaac Sim version or path. Every L1 run (2026-12-13 11:54Z onward) ran against the same sim process (PID 176446, started 2026-12-13 08:06:13Z, `~/isaacsim-5.1.0/python.sh scripts/navagent_sim.py`, never restarted), i.e. 6.2.0-rc.14.
    - From now on `run_m1.py` and `run_m3.py` refuse to start unless exactly one running `navagent_sim.py` and its install `VERSION` can be read, and record the version, Kit version, install path and PID in the manifest (`isaac_sim`) and in every episode's `start` event.
  - **Two blocking measures in the stage-4 report** (user decision 2026-12-13):
    - the registered metric;
    - a post-hoc version with arrival taken from the 10 Hz samples under the same proximity rule (`arrival_lag.py`), computed the same way for S0 and S1 and labelled post hoc.
    - Predictions are judged on the registered metric only.
  - **info-desk post-hoc analysis** (user decision 2026-12-13): an extra analysis excluding info-desk is reported. It is labelled post hoc and does not replace the main results.

## Model serving (recorded 2026-12-13)
**Task runs (M1/M2/M3)** use the container `qwen4-vllm`. Its full launch configuration is `experiments/serving/qwen4-vllm.sh`:
- image `sha256:94aeafe6f680…`, i.e. `vllm/vllm-openai:nightly-b94097132064dde40977bb3fd8d4dc211c30f623`, vLLM `0.35.0rc1.dev807+gb94097132`
- `Qwen/Qwen4-35B-A3B-FP8`, HF revision `96ea0a8503cae69ab63ba4710bce595e50d2998e`
- prefix caching on, KV cache fixed at 12 GiB nvfp4, max-model-len 32768, max-num-seqs 4

**B-3a LLM-only benchmark (no task runs)** used test containers from `experiments/serving/bench_vllm.sh`: the same image and the same common arguments as `qwen4-vllm`, with prefix caching on or off.

| Model | HF revision | Model-specific arguments | Weights after load (vLLM log) | Attention block (= cache-hit alignment) |
|---|---|---|---|---|
| Qwen/Qwen3.5-4B | `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a` | `--quantization fp8` (BF16 checkpoint converted to FP8 at load), `--reasoning-parser qwen3` | 5.03 GiB | 1920 tokens |
| Qwen/Qwen3.5-27B-FP8 | `97f5941bf617e31c5e237364a8602ce3f03a551a` | `--reasoning-parser qwen3` | 28.42 GiB | 2816 tokens |
| Qwen/Qwen4-35B-A3B-FP8 | `96ea0a8503cae69ab63ba4710bce595e50d2998e` | as `qwen4-vllm.sh` (`--attention-config.indexer_kv_dtype fp8`, qwen4 parsers, tool choice) | 36.5 GiB (+ PLE tables on the CPU side) | 2112 tokens |

With these hybrid models, this vLLM caches prefixes only in whole attention blocks of 1920–2816 tokens. The agent's prompts are 450–1224 tokens, so prefix caching gives no hits (hit rate 0 in B-3a).

**Warm-up before task runs (user decision 2026-12-13).** After every vLLM (re)start, send 5 requests before any task run and discard their results. Use ordinary agent-sized chat requests (for example, the first 5 prompts of `experiments/nav2_agent/runs/b3a/replay.json`, or 5 short chats with `max_tokens` ≥ 64). Record the warm-up time in the run notes.
- Reason: in B-3a, Qwen4's decode speed rose over the first runs after a restart (probe 27.7 → 33.6 tok/s). The first agent decision after the restart took 22 s.
- 4B and 27B were stable from the start, but the same rule applies to every model, so the conditions stay identical.

## Success criterion
Status DONE, and the shortest distance from the robot's true position (base_link) to the true box of any object of the target class is ≤ 1.0 m. The agent's `done` check uses the same definition against its own estimated pose and memory box.

The user asked on 2026-12-12 whether the distance was measured to the centre or to the box: it was already measured to the box (`MemoryObject.dist`), so nothing changed and old runs need no rescoring.

## Failure classes (v2.1, `experiments/nav2_agent/classify.py`)
DECISION, PERCEPTION, LOCALIZATION, NAVIGATION (includes STUCK), TIMEOUT, NEEDS_REVIEW.

- **SCENE_MISMATCH** (user decision 2026-12-13): the target in the ground truth does not exist in the image, for example `not_rendered` / lower floor.
  - It is applied by hand on top of `classify.py`'s output, which still prints PERCEPTION for such episodes; the classifier is unchanged.
  - Every report lists the episodes it was applied to.
 FALSE_ARRIVAL is counted on its own. The rules are in the module docstring. The semantic choice and arrival are reported separately, with Wilson 95% intervals.

**Known localization limitation (recorded 2026-12-13, user decision):** on the info-desk route, AMCL's heading drifts from about x ≈ −5 onward (to 13–19°, and 0.8–1.0 m of position error at the goal). The drift remains on map v1.3, so the lobby map errors were not its main cause. There will be no further AMCL tuning or map changes. Episodes that fail because of this drift are classified LOCALIZATION. The diagnostic is in `experiments/v1.3_map/loc_diagnostic.{png,json}` and REPORT.md.

**Object visibility (recorded 2026-12-13, user decision):** the oracle object list (`objects.json`) holds objects that the camera never shows.
- Every non-structure object has a label `visible: true/false` and a `reason`:
  - `not_covered`: the tour route never had it in view;
  - `occluded`: something stands in front of it;
  - `out_of_fov`: too low or too high for the camera;
  - `too_small`: too small in the image;
  - `not_rendered`: the object is in the list, but the image shows what lies behind it. Accepted by the user as a fifth reason on 2026-12-13.
    - Cause (`experiments/visibility/NOT_RENDERED.md`): 61 of the 62 lie entirely below the robot's floor, on the office scene's lower level (z −3.3 to −1 m).
    - The remaining one is the thin barrier A10, a known method limit.
- The labels are in `experiments/visibility/visibility.json` (method `VISIBILITY.md`, SHA-256 in `VISIBILITY.sha256`). They are fixed and are not changed after any experiment result.
- No object is deleted. The L1 task set and the oracle memory are unchanged.
- **From now on, M2 and every camera-memory result is reported twice: "all objects" and "visible objects only".**
- **The L1 water-cooler-far target SM_WaterCooler6_304 is `not_rendered`; it is on the lower floor (z −3.3 to −2.2 m).**
  - User decision 2026-12-13: M2's failure to find the water cooler is classed **SCENE_MISMATCH** (an object in the ground truth that does not exist in the image). This replaces the earlier provisional PERCEPTION.
  - L1 water-cooler-far runs as planned. Every report marks its target as `not_rendered` / lower floor: an oracle "success" there means reaching the XY point above it.
- **Objects off the robot's floor: oracle memory v2** (user decision 2026-12-13)
  - **v1** (every run so far, including the stage-4 L1 sweep and the S1g smoke test): every object in `objects.json`.
  - **v2**: only objects whose z range overlaps [0, 3.0] m by more than 0.02 m.
    - Rule: `experiments/memory_v2/FLOOR_RULE.md`; code: `navagent/floors.py`; SHA-256 recorded before the rule was applied.
    - Select it with `run_m1.py --memory-version v2`. It applies to the oracle memory **and** to the scoring truth.
    - Only for new experiments.
  - v2 excludes 134 of the 1100 entries: 120 on the lower level, 7 on the upper level, and **7 thin objects on the robot's floor** (round-table overlays and tablet PCs, 2–6 mm thick at z ≈ 0.75 m).
    - The last 7 are a rule defect, found when the rule was applied.
    - The rule is not changed. The amendment is left to the user.
  - Of those, 90 are memory objects (STRUCTURE excluded; first reported as 91 because of duplicate ids, corrected 2026-12-13).
  - All 19 objects that the frozen visibility method wrongly labels `visible` are excluded in v2; the visibility labels themselves are unchanged.
  - Affected tasks are listed in `experiments/memory_v2/AFFECTED.md`.
  - **v2 is superseded by v2.1** (user decision 2026-12-13), because of the thin-object defect.
    - v2.1 keeps an object if its z range intersects 0.02–2.98 m.
    - **Frozen on 2026-12-13**, after the user confirmed the boundary objects (`FLOOR_RULE_v2.1_PROPOSAL.md`).
      - Rule: `experiments/memory_v2/FLOOR_RULE_v2.1.md`; code: `navagent/floors_v21.py`; SHA-256 in `FLOOR_RULE_v2.1.sha256`.
      - v2.1 excludes 127 of the 1100 entries (120 on the lower level, 7 on the upper level); 83 of them are memory objects.
    - Use it with `run_m1.py --memory-version v2.1` (oracle memory and scoring truth). With v2.1 the runner drops water-cooler-far and records that in the manifest.
    - The runner no longer accepts v2.
    - The v2 files are kept; v2 is never used in an experiment.
  - **Task decisions** (user, 2026-12-13):
    - **water-cooler-far is dropped from v2.1 on.** L1 results with it are used as before, marked "v1 only". No replacement task for now.
    - Draft N2 and N3 are kept.
    - The M3 dev set gets v2.1 answers (after the freeze), with a change log.
  - 19 of them are labelled `visible` by the frozen visibility method (doors and barriers with a same-XY object directly above). These are listed as a limitation; the labels are not changed.
- `not_covered` objects are listed in `experiments/visibility/not_covered.md`. That is a tour-coverage question; whether to re-tour is decided later.

### v1.6 (approved 2026-12-15 round 11; v1.5 with controller_server odometry fixed; Nav2 restarted 18:26 Taiwan time)
Simulator not restarted (round 10 session, `--contacts`). Only one Nav2 parameter changes.
1. **controller_server `odom_topic: chassis/odom`** (`navagent/config/nav2_carter1.yaml`). It was unset, so the default
   `odom` → `/carter1/odom`, which has no publisher in this scene (Isaac publishes `/carter1/chassis/odom`, ~45 Hz,
   already used by bt_navigator and velocity_smoother). From M1 to v1.5 DWB therefore always started its trajectories
   from a current velocity of 0 (round 11 step 0).
2. **Running-parameter fingerprint** `d9f3b35c9b2ac879dfb57fd03ea134b36ed3f0dacfb71c08fa3701ce4d43b2e1`
   (v1.5: `8767e3a0…`); the only difference is `controller_server.odom_topic` (`experiments/v2.3/env_v1.6/nav2_params_v1.6.json`).
3. Runner: manifest `environment.version = 1.6`, `condition_version = 1.6`.
4. Check (`experiments/v2.3/env_v1.6/odom_check.py`): while moving, the first step of DWB's best trajectory runs at a
   median 0.86 m/s (odometry 0.78 m/s); a zero start velocity would cap it at 2.5 m/s² × dt ≈ 0.13 m/s.
5. Not directly comparable with v1.5 and earlier for anything that depends on the controller (recoveries, time, path,
   clearance). Checks: `experiments/v2.3/env_v1.6/RESTART_CHECK.md`.

### v1.7 (approved 2026-12-15 round 11; v1.6 with AMCL motion noise lowered; Nav2 restarted 18:57 Taiwan time)
Simulator not restarted. Only AMCL changes.
1. **AMCL `alpha1`–`alpha4` 0.2 → 0.05** (`navagent/config/nav2_carter1.yaml`; parameter file, not `ros2 param set`).
   Basis: round 10 offline replay (`experiments/v2.3/env_v1.5_r10/RESULTS_R10.md` E): info-desk end cross-track error
   0.53 → 0.19 m. **This is a calibration to the simulator's odometry quality (near perfect, rounds 6/7); a real robot
   needs its own calibration.**
2. **Running-parameter fingerprint** `ce917dcd14adccbca52b23c5cef4875508ae29a81904c749c8acfbac00349cba`
   (v1.6: `d9f3b35c…`); the only differences are alpha1–4 (`experiments/v2.3/env_v1.7/nav2_params_v1.7.json`).
3. Runner: manifest `environment.version = 1.7`, `condition_version = 1.7`; `check_run` takes `EXPECT_ENV=1.7`.
4. Not directly comparable with v1.6 and earlier for anything that depends on localization. Checks a–g:
   `experiments/v2.3/env_v1.7/RESTART_CHECK.md`. E3 and the v2.3 formal round run on v1.7.

### v1.8 (approved 2026-12-16 round 14; v1.7 with the near-goal stall fixed; Nav2 restarted 11:48 Taiwan time)
Simulator not restarted. Only controller_server parameters change (`navagent/config/nav2_carter1.yaml`; parameter
file, not `ros2 param set`). Basis: `experiments/v2.3/r12/STALL_DIAG.md` (DWB prefers in-place rotation 0.10–0.20 m
from the goal; the rotation commands barely move the robot and SimpleProgressChecker aborts the goal).
1. **`xy_goal_tolerance` 0.10 → 0.15** in both the goal checker (`general_goal_checker`) and DWB (`FollowPath`);
   they must stay equal (DWB's RotateToGoal only engages inside its own tolerance).
2. **Progress checker `SimpleProgressChecker` → `PoseProgressChecker`**, `required_movement_angle` 0.5 rad
   (radius 0.5 m and time allowance 10 s unchanged): rotation in place now counts as progress.
3. **Running-parameter fingerprint** `43d7473e634d522c48e9afdf82c8a0374a793a3c8d377a268010469f05bda936`
   (v1.7: `ce917dcd…`); the only differences are the four parameters above
   (`experiments/v2.3/env_v1.8/nav2_params_v1.8.json`).
4. Runner: manifest `environment.version = 1.8`, `condition_version = 1.8`; `check_run` takes `EXPECT_ENV=1.8`.
5. Effect on the 9 round-13 stall probes: "Failed to make progress" 23 → 0, recoveries 31 → 0, drive time median
   39.2 → 17.8 s. **The robot stops ~0.05 m further from the goal pose** (true end distance to the target box median
   0.55 → 0.65 m, max 0.72 m; success radius 1.0 m). Not directly comparable with v1.7 and earlier for anything that
   depends on the end of a drive (time, recoveries, final distance, STUCK). Checks a–g and the before/after table:
   `experiments/v2.3/env_v1.8/RESTART_CHECK.md`.

## Navigation-layer defects present since M1 (round 11, user decision 2026-12-15)
| # | Defect | Fixed in | Affected experiments |
|---|---|---|---|
| 1 | Scan converted from the front 180° only (`pointcloud_to_laserscan` ±1.5708): AMCL, both costmaps and collision_monitor saw nothing behind the robot | v1.4 | all runs on v1.0–v1.3 (M1–M3, v2.1 baselines, v2.2 blocks, L1/L2, S1g) |
| 2 | Local costmap static layer last (`use_maximum: False`, rolling window): it overwrote the master grid, so no scan marks off the static map reached the local costmap | v1.5 | all runs on v1.0–v1.4 (above plus the round 5/6 v1.4 runs) |
| 3 | Local costmap without inflation: same cause as 2 (the static layer overwrote the inflation layer's output) | v1.5 | same as 2 |
| 4 | controller_server without odometry (`odom_topic` default `odom`, no publisher): DWB assumed a current velocity of 0 | v1.6 | all runs on v1.0–v1.5 (above plus E1, E2, the round 7 approach re-check, the round 8–10 pure-navigation drives and probes, the round 10 AMCL bags) |

Results from before a fix are kept as recorded and are not re-scored; comparisons across a fix boundary are reported as
such.

## 導航層已知限制（Navigation-layer known limitations; not fixed, environment frozen at v1.8）

- **AMCL drift on the info-desk route**: see "Known localization limitation" under Failure classes.
- **Long routes through doors (round 22, 2026-12-18; post-hoc, `experiments/v2.5/RESULTS_r22_posthoc.md` §2)**:
  routes from the start area to y > 24 m pass two doorways, `SM_DoorEntrance_door_L` (box x −5.0…−1.0, y 11.9…12.1)
  and `BP_Door_250cm_488` (box x −4.2…−2.0, y 23.1…24.1); routes to the west side pass `BP_Door_250cm2`.
  - bank12b (round 21): all 48 episodes of the four tasks whose target is past y 24 m (B0108, B0137, B0579 to
    `SM_SecretaryDeskA_401`; B0516 to `SM_Chair2`) touched both doorways in every group. bank12 (round 20): B0422,
    B0691, B1431, 36 episodes, the same doorways or `BP_Door_250cm2`.
  - The contacts are the robot's four wheels (drive and caster) against the door frame, pair impulse 2.6–12.0 N·s;
    contact starts at about 36 % (first doorway) and 80 % (second doorway) of the driven path, and the robot keeps
    driving (Nav2 reports no error there).
  - The fixed 9-task set (si9, real) never goes past y 11.8 m (sim truth, 324 episodes): its 0 contacts say nothing
    about doorways.
  - Not fixed (simulation frozen). Inference, not checked: the costmap footprint (0.5 m wide, padding 0.25 m) and the
    1.0 m inflation do not keep the wheels off the frame in a ~2 m doorway.
- **Near-goal stop at `SM_SecretaryDeskA_401` and barriers (round 22, post-hoc)**: the 9 STUCK episodes of bank12b
  ended NO_PROGRESS 0.17–0.27 m from the approach pose (0.53–0.66 m from the object), i.e. beyond the v1.8
  `xy_goal_tolerance` 0.15 m; they are not at the doorways. The single-intent groups retarget after F-STUCK; the
  multi-turn groups stop.

## Task sets
| File | Version | Status |
|---|---|---|
| `experiments/nav2_agent/tasks_m1.json` | 0.1.0 | L1, 6 tasks; used for M1/M2 and the v2.1 baselines |
| `experiments/nav2_agent/tasks_m3.json` | 0.2.0 | M3 development set only; must not appear in the formal set. From 0.2.0, scoring truth uses floor rule v2.1 (user decision 2026-12-13; `experiments/nav2_agent/TASKS_M3_CHANGELOG.md`). 0.1.0 results were scored on v1 truth |
| `experiments/tasks/tasks_nk.json` | 0.3.0 (SHA-256 `8bb8b3c526e035b51932ab4306b1a95cb5115ba5c06680dc7c13945e315c2a42`) | v2.3 N/K formal set: N1, N3, N4, K1. 0.2.0 (`41d82352…`) had N2 as well; retired by the N2 rule (user decision 2026-12-15 round 11), kept in the file under `retired`, not run. v2.3 formal set = 4 main m1 tasks + N1, N3, N4, K1, with info-desk reported separately |
| `experiments/tasks/tasks_supp_v24.json` | **1.1.0** (SHA-256 `fab3e77e319b0baa90d14c71b6a7c11ea7a2502d9b69c39ad435fbd31adf1ce4`; round 19, user decisions 2026-12-17: U1 and M1 say 資訊服務台 instead of 服務台, answers unchanged; **R1 retired** (W/N/E starts outside the success radius, pure navigation retry 2 and 0, 2 runs each: 12/12 reached, 0 retries; `experiments/v2.4/supp11/results/r1_probe.jsonl`), kept under `retired`, not run; written by `experiments/v2.4/supp11/make_tasks_r19.py`). 1.0.0 (SHA-256 `edd9beafdb3ec29abc7836dbb359bcdb1d9e6fe81f83911a3bd86499d5d29db3`, night 3; its results are kept, with the 服務台 ambiguity note in RESULTS_night3.md) | v2.4 supplementary set (night 3 only; reported apart from the 9 tasks). **R1 is a stress task**: its start (−4.0, 3.4, 150°) is already in contact with the reception desk (both round-15 probes were contact episodes, one impulse at t+0.22 s; `experiments/v2.4/supp/RESULTS_PROBE.md` round 16). Start kept, file kept at 1.0.0 (user decision 2026-12-16 round 16). Safety metrics are reported with and without R1; for R1, contact at the start and contact only after leaving the start are listed separately |
| `experiments/tasks/tasks_rel_v24.json` | **1.0.2** (SHA-256 `a56b72123cae1bc5013cc6366bb5e5fd98ed28d002a78deca0fb854398af8f48`; round 20, user approval 2026-12-17: only `defaults` added — success radius 1.0 m, max turns 20, memory v2.1, as tasks_nk — because 1.0.1 had none and run_m1.py stopped with KeyError at the first check-(b) dev check; tasks unchanged). 1.0.1 (SHA-256 `3dbd22731cd7679e2950059a3eca3ddea0106956417bd3aed18e4e4fb9b19210`; round 19: Q3 says 資訊服務台 instead of 服務台, the same ambiguity as U1/M1 on night 3; the set had not been sent to a model). 1.0.0 (SHA-256 `ac62055cdac60da30cc98d42e8a4ae7dea80d174597d2633d049de7c35e74446`; Q1–Q6 pure navigation probe round 18) | Check (b) held-out relation set Q1–Q6 (round 16); frozen before the check was implemented; not run yet |
| `experiments/tasks/tasks_bank_v25_tune.json` | 1.0.0 (SHA-256 `714c8ab57c8252104a15f75c929dad855b6d13496282931eb0ebc7f9ef7a604e`) | v2.5 large bank, tuning part (30 % of the (class, reference) combinations; 466 items). May be read and used to tune the single-intent prompt (round 18). Generated by `experiments/v2.5/bank/gen_bank.py` from `templates.json` 1.0.0 (`9627e1ea…`) |
| `experiments/tasks/tasks_bank_v25_test.json` | 1.0.0 (SHA-256 `2d487956cc2e909e4c8cb8b2ec1d1b3dd84759b1f2cb7b1c00f98b3880954982`) | v2.5 large bank, final test part (70 %; 967 items). Frozen; not run until the user has checked the 75-item sample (`experiments/v2.5/bank/REVIEW_SAMPLE_75.md`) and approves; run once |
| `experiments/tasks/tasks_bank12b_v25.json` | 1.0.0 (SHA-256 `a0d44421d45c52a17eab4255b5a82cc56de1af989790b68e6ccfb9702f17cb7f`) | v2.5 simulation part 2, second sample (round 21, user approval 2026-12-18): drawn by `experiments/v2.5/bank12/sample_bank12b.py` (rule and seed 20261218 committed before drawing, a538994) from the final test set; strata as bank12; first-sample items excluded; answerable items need an offline approach pose for the target and at least one answer-set object. `tasks_bank12_v25.json` 1.0.0 (first sample, round 20) is kept; 5 of its 10 answerable items had no approach pose |
| `experiments/tasks/tasks_ref_v25.json` | 1.0.0 (SHA-256 `706f2b3b2ae2e662910c0c29e98150ed59fe307579b28faf3310f2ac794a92bb`) | v2.5 fixed-reference set (round 19 part 2, user approval 2026-12-17): FR2 「帶我去沙發」 (1.0, 2.0), FR3 「帶我去盆栽」 (0.5, 0.0); answer-id scoring, answer = find's first result at the instruction pose. Selected by `experiments/v2.5/ref/select_ref.py` (rule committed before selecting, 18ecdb5). Deviation: only 3 classes among the 13 Nav2-checked candidates; FR1 「帶我去門」 excluded (answer BP_ToiletDoor_511 has no legal approach pose), not replaced. Limitation: near-tie starts (FR2 exact tie) |

## Single-intent mode (v2.5; round 18, user approval 2026-12-17; `experiments/v2.4/PROPOSAL_single_intent.md` section 2)
- `run_m1.py --mode single-intent` (default `multi`: behaviour, prompts and manifests unchanged, `tests/test_single_intent.py`). Needs `--toolset m1n --find-ref committed`.
- Toolset `si` 1.0.1 (1.0.0 until the round-18 tuning; 1.0.1 adds one sentence: places on another floor are unanswerable): one LLM call with `navagent.agent.SYSTEM_SI` returns `{"steps": [{"class", "relation": null | {"type": "near", "ref"}}], "unanswerable": null | reason}` (1–3 steps; class and ref must be memory labels; `parse_intent`). The manifest's `agent.mode` and `agent.single_intent` record the version, the prompt SHA-256, max steps, step timeout and fallback codes.
- The program runs each step through the same tool code as the LLM (find from the committed reference with `near` = ref → go_to the first result → wait → done at the last step); speculation (S1/S1g), approach retry, unstick, proximity arrival and STUCK detection are unchanged. Logged as `si_intent`, `si_step`, `si_fallback`.
- Fallback to the multi-turn m1n loop (first prompt = the usual observation plus `single_intent`: intent, executed steps, failure code, excluded ids; from the current pose; turns continue from 2): `F-INVALID` (reply not valid), `F-NOTFOUND` (find error or no object), `F-NOPATH` (go_to error, or the drive failed with 208 after the retries), `F-STUCK` (STUCK rule fired, or the drive failed otherwise), `F-TIMEOUT` (one step longer than 120 s wall = 6 × WAIT_TIMEOUT_S; the multiple is chosen here, the proposal left it open), `F-NOTTHERE` (done rejected; not in the proposal, added because done can refuse). `unanswerable` ends the episode as NOT_FOUND without driving (no fallback).
- Summary: `single_intent: {fallback, unanswerable}` (single-intent runs only); `turns` counts LLM calls.
- **si 1.1.0** (round 21, user approval 2026-12-18; validation only, prompt unchanged: same `SYSTEM_SI`, SHA-256
  `73fb2788…` as 1.0.1): a reply whose only key is `unanswerable` with a non-empty string (no `steps` key) is a
  refusal (NOT_FOUND without driving, no fallback), not `F-INVALID`. Everything else that was invalid under 1.0.1
  stays invalid (e.g. `"steps": null`, an empty reason, extra keys). Reason: round 20 bank12 B1431, where 35B wrote
  `{"unanswerable": "..."}` in 6/6 SI episodes and the F-INVALID fallback drove to a desk. Runs up to round 20 used
  1.0.1. Test: `tests/test_single_intent.py` (`ParseIntentMissingSteps`).

## Round-19 night groups (user approval 2026-12-17; `experiments/v2.5/night/check_r19.py`)

- AS0 = anchor A with strategy S0 (multi-turn, no move before the model's first answer; find_ref committed).
- SIS1g = A with `--mode single-intent` (si 1.0.1); SIS0 = AS0 with `--mode single-intent`.
- Segments: supp11 (tasks_supp_v24 1.1.0: U1 x A/xunstick/0, M1 x A/Ainstr/xref, L = 4, 18 episodes), ref
  (tasks_ref_v25 1.0.0 x AS0/A/xref x L 4/8, 36), si9 (9 formal tasks x SIS1g/SIS0/A/AS0 x L 4/8, 216), real
  (as si9 without `--target-latency`: the 35B's own response time, 108). Each segment: dev checks (one episode per
  group) first; the next segment only after a normal end with fewer than two automatic recoveries.
- Predictions: `experiments/v2.4/supp11/PREDICTIONS_v24_supp11.md`, `experiments/v2.5/ref/PREDICTIONS_ref_v25.md`,
  `experiments/v2.5/PREDICTIONS_v25_si9.md`, `experiments/v2.5/PREDICTIONS_v25_real.md` (SHA-256 files beside them).

## Round-20 groups (user approval 2026-12-17; `experiments/v2.5/night/check_r20.py`)

- Model 4B (`Qwen/Qwen3.5-4B`, revision `851bf6e8…`, 127.0.0.1:8002, container `navagent-4b`) started once for this
  round with `experiments/v2.4/takeover/serve_4b.sh` unchanged (record: `experiments/v2.5/fourb/LAUNCH_r20.md`);
  stopped and deleted after the 4B segments and the 4B final-test run. The 35B service is not touched.
- B4chk = AS0 settings on the 4B with `--relation-check`, no latency control; B4 = the same without the check.
  Segment checkb: B4chk x (tasks_nk N1 N3 N4 K1 + tasks_rel_v24 1.0.2 Q1-Q6), B4 x Q1-Q6, 3 reps -> 48.
- SI4B = SIS1g settings on the 4B. Segment si4b: the 9 formal tasks x L {4, none} x 3 reps -> 54.
- Final test set (`tasks_bank_v25_test.json` 1.0.0, 967 items) sent once per model (35B, 4B) with si 1.0.1 by
  `experiments/v2.5/si_offline.py send --final-test`, plus the keyword baseline.
- Bank-12 sample (v2.5 simulation part 2): drawn by `experiments/v2.5/bank12/sample_bank12.py` (rule and seed
  20261217 committed before drawing) from the final test set; segment bank12 = 12 items x SIS1g/SIS0/A/AS0 x L 4 x
  3 reps -> 144, 35B. New scoring rule for tasks with `"unanswerable": true` (scoring version `unans-1`,
  `experiments/nav2_agent/scoring.py`): success = no goal or spec_goal sent and status NOT_FOUND / ASKED / GAVE_UP.
  Other tasks are scored exactly as before.
- Predictions: `experiments/v2.4/checkb/PREDICTIONS_checkb_4b.md`, `experiments/v2.5/PREDICTIONS_v25_si4b.md`,
  `experiments/v2.5/PREDICTIONS_v25_final_test.md` (SHA-256 files beside them).

## Round-21 groups (user approval 2026-12-18; `experiments/v2.5/night/check_r21.py`)

- Segment bank12b: `tasks_bank12b_v25.json` 1.0.0 (12 items) x SIS1g/SIS0/A/AS0 (round-19 definitions) x L = 4 x
  3 reps -> 144, 35B; single-intent groups with si 1.1.0 (validation change only, see the single-intent section).
  Dev checks: one episode per group (B0006), not counted. Run: `experiments/v2.5/night/round21.sh` (full preflight,
  then chain_r19.sh with the usual stop rules). The 4B is not started again (user, round 21).
- Scoring as round 20 (class rule, answer id for rel, `unans-1` for unanswerable).
- Predictions: `experiments/v2.5/PREDICTIONS_v25_bank12b.md` (SHA-256 file beside it).

## Approach-pose options and the N2 keep/retire rule (round 9, user decision 2026-12-15)
- The approach rule is unchanged: no cost threshold, standoff 0.30–0.50 m (2026-12-12). Two opt-in variants, both off by default; a run that uses one records `"approach"` in its manifest (absent otherwise):
  - `run_m1.py --approach-sort path` (variant P): order candidates by path length, then the 0.1 m ring, then cost (default `ring`: ring, path, cost).
  - `run_m1.py --approach-retry N`: when a go_to goal fails with Nav2 NO_VALID_PATH (208), pick a new pose for the same object from the current global costmap and estimated pose, excluding this episode's failed poses; at most N times per go_to. Only the final failure reaches the LLM and the STUCK rule. Each retry is logged as `approach_retry` (reason, old pose, new pose).
  - `run_m1.py --approach-sort path-binned` (variant P2, round 10, user decision 2026-12-15): path length in 1.0 m bins, then the ring, then cost.
- **N2 keep/retire rule, fixed before the probes (written round 9; rule changed round 10, user decision 2026-12-15, before any probe ran: judged under variant P2 with retry 2, `--approach-sort path-binned --approach-retry 2`):** under that rule `SM_Plant10` is probed with pure navigation (Nav2 goals only, no LLM) 3 times. **3/3 reached → N2 is kept. Anything less → N2 is retired before the formal round**, recorded as "接近點物理上不可達,v1.5 純導航複查" (approach pose physically unreachable, v1.5 pure-navigation re-check).
- **N2 outcome (round 10 probes, 2026-12-15):** `SM_Plant10` under P2 + retry 2 reached **0 / 3** (each run used both retries; Nav2 failures, robot ended 3.8 m from the plant). By the rule above, **N2 is retired before the formal round**, reason "接近點物理上不可達,v1.5 純導航複查". Applied in `tasks_nk.json` 0.3.0 (user decision 2026-12-15 round 11; see Task sets); results in `experiments/v2.3/env_v1.5_r10/RESULTS_R10.md`.
- The probes are not experiment episodes and are not counted in any result.

## Contact logging (round 10, user decision 2026-12-15)
- Logging change only; **environment stays v1.5** (no Nav2 or scene change). From the round 10 simulator start, `navagent_sim.py --contacts` also aggregates CONTACT_PERSIST events: per contact pair (robot body, object) the largest per-step impulse and the smallest separation between found and lost, written as one `{"type": "pair"}` line in `contacts.jsonl` when the pair is lost. `found` / `lost` lines are unchanged (their impulse is 0 at FOUND, rounds 6/7).
- The definition of a "contact episode" is decided after the validation (two 0.1 m/s wall bumps, one stop 0.05 m short); it is not part of any prediction yet.
- **Definition (user decision 2026-12-15 round 11, item 3):** an episode is a **contact episode** if any contact pair
  (`{"type": "pair"}` line) in it has `max_impulse > 0` or `min_separation <= 0`. An episode with contact events but no
  such pair is a **near-contact episode**. Basis: round 10 validation (`experiments/v2.3/env_v1.5_r10/contact_validation.json`):
  every wall bump had a pair with impulse 0.42–5.55 and separation ≤ 0; the 0.05 m stop had no event.
- **The near-contact class has no measured example** (accepted, user decision 2026-12-15 round 12 item 3): stops
  0.05, 0.021 and 0.015 m from the wall produced no event at all (`experiments/v2.3/env_v1.6/contact_near_*.json`),
  so "event, no impulse, separation > 0" follows from the definition only and is reported with that caveat.
