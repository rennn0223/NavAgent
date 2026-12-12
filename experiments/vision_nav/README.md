# Vision-only navigation experiment (headless Isaac Sim)

Can a robot reach a named object using **only its front camera**, with a small detector as the
perception layer and a text-only LLM making each decision? No map, no lidar, no AMCL, no Nav2.

This experiment is deliberately **outside the `ros2_agent` package**. NavAgent is preview-only
(SPEC TB-5, §1.4 lists VLM / robot control / Isaac Sim runtime as out of scope); this loop executes
motion in simulation, so it lives here and imports nothing from `ros2_agent`.

```
front RGB (320x240) ──► detector ──► structured detections ──► LLM (text only) ──► strict-JSON action
      ▲                 OWLv2 or       label, confidence,        Qwen4, thinking      FORWARD 0.5 m
      │                 oracle         bearing, size, bottom     off, no retries      TURN_LEFT/RIGHT 30°
      │                                                                                STOP
      └──────────── motion primitive executed in Isaac Sim ◄── program validates ◄─────┘
                    (closed loop on ground-truth pose)
Scoring: simulator ground truth only — success = STOP within 1.0 m of any target-class instance's XY box.
```

The policy never sees pixels, poses or distances. Ground truth is used only to execute a commanded
primitive exactly (a perfect wheel-odometry stand-in) and to score.

## Files

| File | Role |
|---|---|
| `run_episodes.py` | Entry point: boots Isaac Sim headless, runs tasks, writes the run directory |
| `sim_env.py` | Scene pruning (other robots, 112 OmniGraphs, stock sensors off), camera, motion primitives, scoring geometry |
| `detector.py` | `Detector` (OWLv2, `google/owlv2-base-patch16-ensemble`) and `OracleDetector` (renderer 2D boxes from USD semantics) |
| `policy.py` | Prompt, strict action contract, OpenAI-compatible client (stdlib only; unit-tested in `tests/test_vision_nav_policy.py`) |
| `tasks.json` | Start poses, goal phrase, `target_class`, limits (`min_start_dist_m` rejects trivial starts) |
| `analyze.py` | Per-episode table from run directories (start/final distance, actions, goal-seen ratio, blocked count) |

## Running

Isaac Sim's own Python (it bundles torch + transformers); keep conda out of the environment:

```bash
cd ~/NavAgent
env -i HOME=$HOME PATH=/usr/bin:/bin ~/isaacsim-5.1.0/python.sh experiments/vision_nav/run_episodes.py \
    [--detector owlv2|oracle] [--trials 2] [--only sofa-behind] [--max-steps 10] [--no-frames] [--dome-intensity 1000]
python3 experiments/vision_nav/analyze.py experiments/vision_nav/runs/<run_id>
```

Needs the LLM at `--endpoint` (default `http://127.0.0.1:8001/v1`, `Qwen/Qwen4-35B-A3B-FP8`).
OWLv2 weights are read from the Hugging Face cache.

Each run writes `experiments/vision_nav/runs/<UTC>_<id>/` (git-ignored):
`manifest.json` (all conditions: scene, pruning, camera, lighting, detector, policy sampling),
`<task>.jsonl` (per step: ground truth, detections, LLM request/raw reply/action, executed motion),
`frames/` (camera images), `summary.json` (per-task result, peak RSS).

## Conditions worth knowing

- **Lighting**: the stock office lighting is too dark for the detector; a dome light (intensity 1000)
  is added and recorded in the manifest.
- **Oracle detector**: prim names are mapped to classes (`detector.ORACLE_CLASSES`) and applied as USD
  semantics; the same mapping defines task targets. Running both detectors on the same tasks separates
  perception errors from decision errors.
- **Cost**: boot ≈ 10–20 s with a warm shader cache (first ever boot ≈ 2.5 min); peak process RSS ≈ 7–7.6 GB;
  ≈ 3.5 s per step (render + OWLv2 ≈ 0.45 s + LLM ≈ 1.3 s + motion settle).
- **What the policy gets beyond detections**: whether its last FORWARD actually moved (a bump/odometry signal,
  `blocked`), and counters derived from its own action history (`turns_in_a_row`, `goal_memory`). It never gets
  pose, distance, map or depth. `goal_view`, `near` and `obstacles_ahead` are deterministic functions of the
  current detections, computed by the program so the LLM does not do geometry.
- **Success radius** is 1.0 m from the robot base centre to the target's XY bounding box. The camera cannot
  see the floor closer than ≈1.03 m ahead of the base, which is why v0.6 adds a final-approach FORWARD.

## Results (2026-12-12, Office scene, Qwen4-35B-A3B-FP8, thinking off)

Each policy version fixes a failure read from the previous run's logs; every fix has a regression test in
`tests/test_vision_nav_policy.py`. Tasks v0.3 and earlier differ from the final 5-task set (see `tasks.json`
`removed`), so compare rows with the same task set. n = 10 episodes per row (5 tasks x 2 trials) is small:
treat differences of 1-2 episodes as noise.

| Policy | Detector | Success | Reached ≤1 m at some step | Run |
|---|---|---|---|---|
| 0.1 | OWLv2 (argmax, area cap 0.6) | 0/3 | – | `20261211T210527Z_6d5f74f0` (3 old tasks) |
| 0.1 | oracle | 2/3 | – | `20261211T211702Z_42b1cf43` (3 old tasks) |
| 0.5 | oracle | 6/10 | – | `20261211T215645Z_2b3d434d` |
| 0.6 | oracle | 8/10 | – | `20261211T221807Z_9d489fe2` |
| 0.6 | OWLv2 (argmax, area cap 0.6) | 2/10 | – | `20261211T223522Z_8e1eac91` |
| 0.7 | oracle | **9/10** | 9/10 | `20261211T231219Z_968611d6` |
| 0.7 | OWLv2 (multi-label) | 4/10 | 5/10 | `20261211T232823Z_7c30071a` |
| 0.8 | OWLv2 (multi-label) | 3/10 | 6/10 | `20261212T000030Z_2f031ece` |
| 0.8 | oracle | 7/10 | 8/10 | `20261212T003721Z_0997809c` |
| 0.9 | OWLv2, **dome light 3000** (lighting check, 1 trial) | 2/5 | 2/5 | `20261212T005923Z_30537d4a` |
| 0.9 | OWLv2 (multi-label) | 4/10 | 5/10 | `20261212T013721Z_73e9ba2a` (run in parallel with the next row) |
| 0.9 | oracle | 7/10 | 8/10 | `20261212T014115Z_283b7127` |

### What each version fixed

| Version | Failure seen in the logs | Fix |
|---|---|---|
| 0.2 | LLM accepted "reception desk" as the goal "information desk"; ±30° turns overshot a target at 18° | `goal_view` = exact-label goal only (program-computed); goal bearing in history; OWLv2 score ≥ 0.25 |
| 0.3 | With several sofas in view, steering by the largest alternated between two sofas forever | steer by the goal instance ahead / nearest the centre |
| 0.4 | Target at ±15.x° flipped side on every 30° turn (camera parallax); FORWARD into an obstacle 24× | "ahead" window 20° (> turn/2 + margin); `blocked` feedback |
| 0.5 | STOP at 1.08–1.10 m; drove into a sofa; a rope barrier was not labelled at all | program-computed `near`; `obstacles_ahead` cue; oracle classes for walls/glass/pillars/barriers; 60 steps |
| 0.6 | camera cannot see the floor closer than ≈1.03 m, so "near" appears right at the 1 m boundary | final approach: one more FORWARD after first near |
| 0.7 | barrier ping-pong; 30 turns in a row (8-entry history hid the 12-turn rule); OWLv2 argmax let "barrier" 0.36 hide "reception desk" 0.26 on the same box; area cap erased the goal up close | detour rule; program-counted `turns_in_a_row`; near goal first; OWLv2 multi-label decoding; area cap removed |
| 0.8 | OWLv2 flicker around the threshold restarted a full scan | `goal_memory` (last sighting within 3 steps) |
| 0.9 | `goal_memory` reported the side as observed, ignoring turns made since → overshoot oscillation (oracle info-desk 2/2 → 0/2) | memory bearing corrected by the turns commanded since |

### Findings

1. **The decision layer is not the bottleneck any more.** With perfect perception (oracle) the text-only LLM
   reaches 9/10 (v0.7; v0.8–0.9 7/10, within noise at n = 10 — `goal_memory` was aimed at OWLv2 flicker and did not
   measurably help either detector). Most of v0.1→v0.7 came from moving geometry out of the LLM into deterministic,
   tested functions (`goal_view`, `near`, `obstacles_ahead`, counters) and leaving the LLM the rule choice.
2. **Perception is the bottleneck.** Same policy, OWLv2 instead of oracle: 7–9/10 → 3–4/10 (v0.7–v0.9). In OWLv2 runs the
   robot is within 1 m of the target at some step more often than it succeeds (5–6/10 vs 3–4/10): it gets
   there but OWLv2 does not recognise the target up close (a reception counter at 0.4 m is a wooden panel).
3. **`info-desk` is a perception/vocabulary problem.** `SM_InformationDesk_*` is a narrow dark kiosk
   (0.26 × 0.35 m footprint) in a dark area; OWLv2 reports "information desk" in 2/120, 7/120 and 9/84 frames
   (v0.6/0.7/0.8, false positives included) and once produced a false positive 9 m away that the LLM stopped on. Changing the goal phrase (e.g. "information kiosk") or
   the lighting would change the task, so this is left for a decision.
4. **Lighting is not the main OWLv2 problem.** Tripling the added dome light (1000 → 3000) did not raise the
   info-desk sighting rate (7/60) or success (2/5). Its one far STOP was an OWLv2 false positive: a glass wall
   labelled "reception desk" at 0.26, just above threshold, which the policy correctly treated as near + ahead.
5. **Known limitation: invisible obstacles.** A rope between stanchions near (3, 5.9) blocks `sofa-from-c2` in
   about half the trials; vision gives nothing to avoid, and the policy has no pose memory to remember "this
   heading is blocked".
6. **Contract holds.** One `BAD_REASON` (reason > 500 chars) in ≈ 3000 LLM calls across all runs; raw replies are logged on
   contract failure since v0.7.

### Open decisions (not changed without you)

- Goal phrase / target for `info-desk` (kiosk vs desk), and whether lighting is part of the task.
- Whether a program-side check should reject `STOP` when `goal_view` is null (v0.8 OWLv2 stopped 9 m away on
  memory alone) — it would change the failure mode, not the success count.
- Whether to allow heading memory from commanded turns (dead reckoning) to escape invisible obstacles —
  beyond "vision only".
- A stronger detector or fine-tuned vocabulary is the most promising next step.
