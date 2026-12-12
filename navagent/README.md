# NavAgent v2: LLM high-level decisions, Nav2 execution

The thesis system (SPEC Part IV). A user gives a natural-language instruction. An LLM agent maps it to an object in a semantic memory and chooses goals. Nav2 drives there and avoids obstacles. The LLM never outputs velocities. It cannot see or propose coordinates either: stopping poses are computed and checked by `goals.py` (NTB-1, NTB-2).

```
instruction ─▶ Agent (slow, LLM, one tool per turn) ─▶ GoalValidator ─▶ Nav2 (fast) ─▶ robot
                  ▲                                                        │
                  └──────── semantic memory (M1: oracle) ◀─────────────────┘
```

`go_to` returns as soon as the goal is sent, so the robot keeps driving while the LLM produces its next reply (NTB-3). `done` is accepted only when the estimated pose is within 1.0 m of the object.

## Files

| File | Role |
|---|---|
| `agent.py` | Agent loop and the system prompt. Tools: `find`, `go_to`, `wait`, `done`, `ask_user`, `give_up`. Strict reply contract. |
| `goals.py` | Stopping pose next to an object: free with room for the Carter body, 0.30–0.50 m from its box, facing it. |
| `memory.py` | Semantic memory (objects with label and XY box). M1 loads the simulator's object dump as the **oracle** condition. |
| `occupancy.py` | Occupancy grid with ROS semantics; reads Nav2 map YAML+PNG (stdlib PNG reader). |
| `llm.py` | OpenAI-compatible client: JSON mode, thinking off, returns `content` only. |
| `ros_backend.py` | The only rclpy module: NavigateToPose client, `/carter1/map`, TF pose, odometry, initial pose, costmap clearing. |
| `labels.py` | Prim-name → class table for the Office scene (oracle memory and scoring). |
| `config/carter1_nav.launch.xml` | Nav2 for carter1 only, no RViz. |
| `config/nav2_carter1.yaml` | Stock carter1 office params with three fixes, each commented `navagent:`: AMCL `map_topic` was `/carter2/map`; the local costmap 3D-lidar layer read `/scan`, which has no publisher; `xy_goal_tolerance` 0.25 → 0.10. |

Core modules are stdlib-only and tested without ROS (`tests/test_navagent.py`, fake LLM and fake navigation).

## Running M1 (simulation, headless)

Three processes; the first two in tmux:

```bash
# 1. Isaac Sim, headless: Office scene, carter1 only, camera graphs off, ROS 2 bridge on
env -i HOME=$HOME PATH=/usr/bin:/bin ~/isaacsim-5.1.0/python.sh scripts/navagent_sim.py --io-dir /tmp/navagent_io

# 2. Nav2 for carter1 (host Jazzy; deactivate conda first)
source /opt/ros/jazzy/setup.bash && source ~/IsaacSim-ros_workspaces/jazzy_ws/install/setup.bash
ros2 launch navagent/config/carter1_nav.launch.xml

# 3. Episodes (system python, not conda's)
source /opt/ros/jazzy/setup.bash
/usr/bin/python3 experiments/nav2_agent/run_m1.py --io-dir /tmp/navagent_io --trials 2
```

`--io-dir` is a small file protocol between the runner and the simulator:
- `objects.json`: labelled prims with world XY boxes.
- `gt_pose.json`: ground-truth robot pose at about 20 Hz.
- `reset.json` / `reset_done.json`: teleport requests.

Ground truth is used only for scoring and for the labelled oracle memory (NTB-6).

The runner, for each episode:
1. Cancels navigation and teleports the robot to the start.
2. Re-initialises AMCL and clears the costmaps.
3. Runs the agent.
4. Scores the final ground-truth pose: success = the agent said `done` and the robot is within 1.0 m of any prim of the target class.

A 10 Hz sampler records wheel speed, Nav2 state and whether the LLM is generating. Logs go to `experiments/nav2_agent/runs/<run_id>/` (git-ignored).

## M1 results (oracle memory, Qwen4-35B-A3B, thinking off)

Tasks: `experiments/nav2_agent/tasks_m1.json`. Six L1 instructions in Chinese and English; five reuse the vision-nav starts and targets.

| Run | Change | Success |
|---|---|---|
| `20261212T052610Z_1542a0ec` | first full run (standoff 0.35–0.60 m, Nav2 xy tolerance 0.25) | 6/12 |
| `20261212T053406Z_21a68f49` | standoff 0.30–0.50 m, xy tolerance 0.10 | **12/12** |

The first run's six failures were not wrong decisions. In every episode the agent picked the right object and Nav2 reached the goal. The robot then stopped 1.08–1.31 m from the object. Three effects add up:
- the goal is placed on the robot's side of the object;
- Nav2 stops up to `xy_goal_tolerance` short of it;
- AMCL drifts up to about 0.25 m from the truth.

In the second run, median wall time per episode was 32 s, with 4.5 LLM turns and 8 s of LLM time.

**Stop-and-go** (second run, median per episode): the robot waits about 3.6 s for the first two LLM turns (`find`, `go_to`) before it moves. During the drive the LLM is still consulted for 2.3 s, but the robot was stationary during only 0.6 s of that, and it was not waiting for the LLM. In vision-nav the robot stopped for perception and the LLM before every 0.5 m step: 42% of episode time.

Known issues:
- AMCL error reached 0.75 m in one episode. The local costmap's 2D lidars (`front_2d_lidar`, `back_2d_lidar`) have no publisher in this scene.
- With a 0.10 m tolerance, Nav2 sometimes hunts near the goal. One episode took 145 s of driving, though it was already within 0.4 m.
- The first-move delay could be halved by a `go_to` that takes a class name. Not done yet: it changes the tool set.
