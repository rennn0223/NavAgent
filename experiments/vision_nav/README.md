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
