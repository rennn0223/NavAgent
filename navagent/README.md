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
| `ros_backend.py` | The only rclpy module: NavigateToPose client, `/carter1/map`, TF pose (now and at a past sim time), odometry, initial pose, costmap clearing; for B2, `/carter1/scan` and velocity into `cmd_vel_nav` (Nav2's smoother + collision monitor). |
| `labels.py` | Prim-name → class table for the Office scene (oracle memory and scoring). |
| `mapping.py` | M2 camera memory: robot-relative detections + AMCL pose at the frame time → object tracks; a track becomes memory after N sightings in different frames. Also scores a memory against truth. |
| `owl_detector.py` | OWLv2 detector, software auto-exposure, depth lifting to `base_link`. Needs torch: runs in Isaac Sim's python only. |
| `vlm_detector.py` | Qwen4 (local VLM) as a detector: grounding prompt, 0–1000 boxes → 0–1. Stdlib. |
| `seq_baseline.py` | Baseline **B2** (velocity sequences, after Unitree RobotSkills): plan guards, plan timeline, lidar reflex, executor. Breaks NTB-1 on purpose; simulation only. |
| `chat.py` | Chat front end (not an experiment runner): `ChatSession` runs each instruction in a worker thread with the unchanged `Agent`, narrates its log events in plain language, makes `ask_user` a round trip (`ChatAgent`, chat only), `/stop`, confirm-each-move, JSONL conversation log. `EndpointClient`: any OpenAI-compatible server, key from an environment variable only. |
| `mock.py` | Demo backend for the chat: `MockNav` (straight line at a fixed speed in wall time, always arrives, ignores obstacles) and a made-up 16 m x 10 m room (15 objects). Not the Office scene; not used by any experiment. |
| `zh.py` | Optional Simplified -> Traditional (Taiwan) conversion of model text for the chat screen (OpenCC s2twp if installed) |
| `cli.py`, `doctor.py` | Entry points `navagent-chat` and `navagent-doctor` (pyproject). `--backend ros` loads `experiments/nav2_agent/chat_ros.py` from a repository checkout: the SIS1g settings of the experiments (oracle memory v2.1, path-binned + 2 retries, unstick) through `run_m1.make_validator`. It reads the object dump, so it stays on the runner side. Not yet run against the simulator. |
| `config/carter1_nav.launch.xml` | Nav2 for carter1 only, no RViz. |
| `config/nav2_carter1.yaml` | Stock carter1 office params with three fixes, each commented `navagent:`: AMCL `map_topic` was `/carter2/map`; the local costmap 3D-lidar layer read `/scan`, which has no publisher; `xy_goal_tolerance` 0.25 → 0.10. |

Core modules are stdlib-only and tested without ROS (`tests/test_navagent.py`, fake LLM and fake navigation).

## Chat front end (navagent-chat)

Type a sentence, the robot goes there, and the screen says what it is doing. Install: see the main README ("Installing the chat demo"); from a checkout, `python3 -m navagent.cli` does the same as `navagent-chat`.

```bash
navagent-chat --endpoint http://127.0.0.1:8001/v1 --model Qwen/Qwen4-35B-A3B-FP8          # mock backend (default)
navagent-chat --backend ros --io-dir <sim io dir> --endpoint ... --model ...           # Nav2 backend, see below
```

- **Backends** (`--backend`): `mock` (default) needs no ROS: a built-in demo room, timed driving (`--speed`, m/s), always arrives. `ros` uses the experiments' Nav2 backend with the SIS1g settings; it needs a repository checkout, ROS 2 Jazzy sourced, the system python, the simulator running with `--io-dir`, and Nav2 (REPRODUCE.md section 3).
- **Rule mode** (`--model rules`, try this first): no model service at all. The target comes from the keyword rule of the round-23 colloquial test (`navagent/rules_mode.py`: a verbatim copy of `si_offline.keyword_intent`, checked against the original on every bank item and colloquial sentence by `tests/test_rules_mode.py`; `navagent/rules.py` unchanged). The start banner and the first and last line of every answer say "規則模式，不是語言模型". A sentence without a class keyword gets "規則模式聽不懂這句話；接上語言模型後可以處理" and nothing is guessed. Single intent only; a fallback cannot go multi-turn and says so.
- **Model**: `--endpoint`/`--model` (or `NAVAGENT_LLM_ENDPOINT`/`NAVAGENT_LLM_MODEL`). Any OpenAI-compatible server. `--api-style vllm` (default) sends the experiments' body (thinking off, Qwen sampling); `--api-style openai` sends only standard fields. The key comes only from the environment variable named by `--api-key-env` (default `NAVAGENT_API_KEY`); there is no option that takes the key, and it is never written to the log.
- **Mode**: default single intent with gated move-first (`--mode single --strategy S1g`); on a fallback condition it hands over to multi-turn exactly as in the experiments and the screen says why. `--mode multi` or `/mode multi` switches to multi-turn.
- **Screen**: 理解中 / 先往〈物件〉移動，確認中 / 已確認目標 / 改去〈物件〉：原因 / 行駛中與剩餘距離 / 已到達 / 需要你確認：〈問題〉 / 做不到：〈原因〉. Object ids, agent events and the pose only with `--verbose`. `--lang en` for English.
- **Prompt** (chat 0.1.2): in a terminal the `>` prompt appears only when the program waits for you: when a turn's last line has been printed, or after a question. While the robot drives there is no prompt, but what you type is still read, so `/stop` works at any time. Piped input is unchanged. The transcripts below were recorded with 0.1.1 through a pipe, where the prompt is not drawn, so they look the same with 0.1.2.
- **Model's words** (chat 0.1.1): the reason after 做不到 is a fixed explanation chosen by the outcome code (refused / gave up, with the earlier fallback / stuck / no answer from the model service / too many turns ...); the model's own reason is appended only with `--verbose`, as written. The model's question (`ask_user`) is shown converted Simplified -> Traditional Chinese with Taiwan phrasing when you typed Chinese, and as is when you typed English. The conversion uses the optional OpenCC package (`navagent[zh]`, pinned 1.4.2, offline); without it the question is shown unchanged and `navagent-doctor` prints the install line. The log always keeps the model's original text. Prompts, the agent and the experiment code are untouched; rule mode does not use the model's words at all.
- **Asking back**: when the model calls `ask_user`, the question is shown, the robot stops, your answer goes back to the model as the tool result and the conversation continues. This exists only in the chat front end; `run_m1.py` still ends the episode at `ask_user`.
- **Commands**: `/status`, `/stop` (cancel the goal and stop; works any time, also while the model is answering), `/mode single|multi`, `/help`, `/exit`. Ctrl-C = `/stop` while working, `/exit` otherwise.
- **Safety**: `--confirm-each-move` is on by default for `ros` and off for `mock`: before every navigation goal (move-first, go_to and approach retries) the destination is shown and the robot waits for `y`; anything else cancels the instruction. A real robot still needs the user's explicit consent before every move (NTB-5); the chat is not an emergency stop.
- **Logs**: one JSONL file per conversation in `~/.local/state/navagent/chat/` (outside the repository; `--log-dir` to change): your lines, every status line, every agent event and the outcome. No API key, no reasoning content.
- **Piped input**: with input that is not a terminal, each line waits until the previous instruction has finished or asks a question (except `/stop`), and is echoed.

With a real model (35B, mock backend, 2026-12-20; seven scenarios plus five colloquial sentences, what the model asked back and how it continued): [docs/examples/CHAT_REAL_MODEL_2026-12-20.md](../docs/examples/CHAT_REAL_MODEL_2026-12-20.md). Not experimental data.

Rule mode (mock backend, `--model rules --speed 1.5`, recorded again 2026-12-20 for chat 0.1.1; identical to the 0.1.0 recording apart from the version in the first line; real output, no model):

```text
$ navagent-chat --backend mock --model rules --speed 1.5
NavAgent 對話介面 0.1.1（後端：mock）。打 /help 看用法。
目前是規則模式：用關鍵字規則找目標，不是語言模型，也不連任何模型服務。
> 去沙發
理解中…（規則模式，不是語言模型）
先往〈沙發〉移動，確認中
已確認目標：〈沙發〉
繼續往〈沙發〉行駛
行駛中，剩餘約 1.7 m
已到達〈沙發〉
完成。（規則模式，不是語言模型）
> 沙發旁邊的盆栽
理解中…（規則模式，不是語言模型）
已確認目標：〈沙發〉旁邊的〈盆栽〉
行駛中：前往〈盆栽〉，約 2.3 m
已到達〈盆栽〉
完成。（規則模式，不是語言模型）
> 先去飲水機再去椅子
理解中…（規則模式，不是語言模型）
已確認目標：依序 〈飲水機〉 → 〈椅子〉
行駛中：前往〈飲水機〉，約 12.1 m
行駛中，剩餘約 7.7 m
行駛中，剩餘約 3.2 m
已到達〈飲水機〉
行駛中：前往〈椅子〉，約 5.9 m
行駛中，剩餘約 4.6 m
行駛中，剩餘約 0.1 m
已到達〈椅子〉
完成。（規則模式，不是語言模型）
> 我要喝水
理解中…（規則模式，不是語言模型）
規則模式聽不懂這句話；接上語言模型後可以處理
> 廁所
理解中…（規則模式，不是語言模型）
規則模式聽不懂這句話；接上語言模型後可以處理
> /mode multi
規則模式只有單次意圖；要用多輪請接上語言模型
> /exit
再見。
```

Sample session (mock backend, `--speed 1.5`, recorded 2026-12-20 on this branch). **The model here is the stand-in server `tests/fake_openai_server.py`, which answers with the keyword rule, not a language model** (the 35B service was stopped); it shows the screen flow, not model quality. Recorded again for chat 0.1.1: the refusal line is now the fixed explanation, not the stand-in's English text.

```text
NavAgent 對話介面 0.1.1（後端：mock）。打 /help 看用法。
> 去沙發
理解中…
先往〈沙發〉移動，確認中
已確認目標：〈沙發〉
繼續往〈沙發〉行駛
行駛中，剩餘約 1.7 m
已到達〈沙發〉
完成。
> 先去飲水機再去沙發
理解中…
已確認目標：依序 〈飲水機〉 → 〈沙發〉
行駛中：前往〈飲水機〉，約 14.2 m
行駛中，剩餘約 9.7 m
行駛中，剩餘約 5.2 m
行駛中，剩餘約 0.7 m
已到達〈飲水機〉
行駛中：前往〈沙發〉，約 12.2 m
行駛中，剩餘約 8.4 m
行駛中，剩餘約 3.9 m
已到達〈沙發〉
完成。
> /status
狀態：閒置
模式：單次意圖（失敗時退回多輪）；先動：S1g；每次移動前確認：關
> 帶我去二樓
理解中…
做不到：要去的地方不在機器人的記憶裡，或這句話不是要移動的指令
> 去飲水機
理解中…
先往〈飲水機〉移動，確認中
已確認目標：〈飲水機〉
繼續往〈飲水機〉行駛
行駛中，剩餘約 7.7 m
> /stop
已停止：目標已取消，車子停下。
> /mode multi
模式改為：多輪（下一個指令起生效）
> 帶我去看看
理解中…
需要你確認：要去哪一種地方？例如沙發、桌子、飲水機。
> 椅子
在記憶裡找〈椅子〉
行駛中：前往〈椅子〉，約 0.1 m
已到達〈椅子〉
完成。
> /exit
再見。
```

Model text on screen (chat 0.1.1, recorded 2026-12-20). **The model is again the stand-in server**, started with `--lang-style mirror` so that it writes Simplified Chinese for a Chinese instruction and English for an English one, as the 35B did; OpenCC 1.4.2 was installed. Mock backend, `--mode multi --speed 3`:

```text
NavAgent 對話介面 0.1.1（後端：mock）。打 /help 看用法。
> 帶我去那邊
理解中…
需要你確認：請問您想讓我帶您去哪個地方？例如沙發、桌子、飲水機。
> 沙發
在記憶裡找〈沙發〉
行駛中：前往〈沙發〉，約 6.2 m
已到達〈沙發〉
完成。
> take me over there
理解中…
需要你確認：Which kind of place should I take you to? For example a sofa, a table or the water cooler.
> water cooler
在記憶裡找〈飲水機〉
行駛中：前往〈飲水機〉，約 14.2 m
行駛中，剩餘約 5.4 m
已到達〈飲水機〉
完成。
> /mode single
模式改為：單次意圖（失敗時退回多輪）（下一個指令起生效）
> 帶我去二樓
理解中…
做不到：要去的地方不在機器人的記憶裡，或這句話不是要移動的指令
> /exit
再見。
```

The same with `--verbose` (only the question and outcome lines shown here): the model's own reason is appended, unconverted.

```text
> 帶我去那邊
需要你確認：請問您想讓我帶您去哪個地方？例如沙發、桌子、飲水機。
> 沙發
> take me over there
需要你確認：Which kind of place should I take you to? For example a sofa, a table or the water cooler.
> water cooler
> /mode single
> 帶我去二樓
做不到：要去的地方不在機器人的記憶裡，或這句話不是要移動的指令（模型原文：记忆里没有符合这句话的东西。）
> /exit
```

The log keeps the model's original text: for the first question, `"kind": "model_text"` with `"original": "请问您想让我带您去哪个地方？…"` and `"shown": "請問您想讓我帶您去哪個地方？…"`.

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
3. Checks Nav2 health (`navagent/health.py`): every lifecycle manager is active, every core node is in state `active`, and Nav2 accepts a test goal and acknowledges its cancel within 5 s each. If the check fails, the whole run stops, `HEALTH_FAILED.json` is written in the run directory, and the runner exits with code 3.
4. Runs the agent.
5. Scores the final ground-truth pose: success = the agent said `done` and the robot is within 1.0 m of any prim of the target class.

A 10 Hz sampler records wheel speed, Nav2 state and whether the LLM is generating. Each episode summary reports every time metric in both wall time and simulation time, with the episode's mean simulation rate (`time`, from `experiments/nav2_agent/timing.py`). A metric is flagged when the two clocks disagree a lot.

The model server is set in one place: `--endpoint`, or the environment variable `NAVAGENT_LLM_ENDPOINT` (default `http://127.0.0.1:8001/v1`). This applies to the agent, the VLM verifier, and the perception scripts. Every request logs which model answered (`model_served`), and `summary.json` counts the answering models per client (`llm_served`).

`run_m1.py --inject-delay <s>` holds every LLM reply back by `<s>` seconds (`navagent/latency.py`), for latency-sweep experiments. The default is 0 (off). The delay is recorded in each reply's metadata and in the manifest.

`run_m1.py --target-latency <L>` (or `--target-latency-dist <json> --target-latency-model <m> --target-latency-seed <n>`) fixes each LLM call's latency in simulated time. The reply is held until the simulator clock has advanced L since the request. Replies that arrive later are counted as overruns. See `experiments/CONDITIONS.md`.

`run_m1.py --strategy S0|S1|S1g` chooses the speculation strategy (default S0 = wait, as before). S1 drives to the nearest rule-baseline candidate (`navagent/rules.py`) while the first LLM requests run; S1g does so only if the high-confidence gate passes. The speculation never shows in the LLM's context. Rules: `experiments/v2.1_stage4/S1_RULES.md`; the runner refuses to start if that document or `RULE_BASELINE.md` no longer matches `S1_RULES.sha256`.

`run_m1.py --reset-mode fixed|converge` sets how each episode is reset. The default, `fixed`, uses the old fixed sleeps. `converge` waits until the robot has stopped, AMCL has converged on the start pose, and the global costmap has updated once; each wait is capped at the old fixed time. `converge` is approved only for new experiments after the stage-4 L1 sweep; its criteria are in `experiments/RESET_CONVERGE.md`.

`run_m1.py --memory-version v1|v2.1` selects the oracle memory floor version, which also applies to the scoring truth.

- `v1`, the default, uses every object.
- `v2.1` keeps only objects on the robot's floor (`experiments/memory_v2/FLOOR_RULE_v2.1.md`) and drops the task water-cooler-far.
- The runner refuses to run if the rule no longer matches its recorded SHA-256.
- `run_m3.py` takes the version from the task file: `tasks_m3.json` 0.2.0 uses `v2.1`.

`run_m1.py --resume <run dir>` continues an interrupted run. It keeps finished episodes and reruns the others. It refuses to resume if the run conditions differ.

Logs go to `experiments/nav2_agent/runs/<run_id>/` (git-ignored).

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

## M2: camera memory (OWLv2 / Qwen4 VLM)

Procedure (all headless):

```bash
scripts/navagent_stack.sh <io> --camera 480x640                 # sim + Nav2 in tmux (no perception worker)
/usr/bin/python3 experiments/nav2_agent/tour_m2.py --io-dir <io> # fixed lobby route, 12 stops x 4 headings
~/isaacsim-5.1.0/python.sh scripts/navagent_detect_offline.py --tour runs/<tour> --detector owl   # or vlm
python3 experiments/nav2_agent/build_memory.py --tour runs/<tour> --detector owl --threshold 0.25 --min-hits 5
/usr/bin/python3 experiments/nav2_agent/run_m1.py --io-dir <io> --trials 2 --memory runs/<tour>/memory_owl_t0.25_h5_est.json
```

The tour records a frame every simulated second with the AMCL pose at that frame's time, so detectors are compared on identical frames. Memory is built from the **estimated** pose only; a ground-truth-pose build exists for analysis and the task runner refuses it (NTB-6). Both detectors see the same software auto-exposure (the scene renders at a mean brightness of ~17/255; scene lighting is unchanged).

Tour `tour_20261212T072354Z_a37a6d`: 646 frames, AMCL error median 0.20 m (p90 0.41 m), yaw p90 7.7°.

Memory quality (precision = memory objects with a same-class truth box within 1 m; recall over the lobby's task-class objects):

| Detector, threshold, sightings | Objects | Precision | Sofa recall | Reception desk recall | Info desk | Water cooler |
|---|---|---|---|---|---|---|
| OWLv2 ≥0.25, ≥2 | 108 | 0.51 | 10/10 | 16/20 | 0/2 | 0/1 |
| OWLv2 ≥0.25, ≥5 | 74 | 0.58 | 10/10 | 14/20 | 0/2 | 0/1 |
| OWLv2 ≥0.25, ≥2, true pose (analysis) | 92 | 0.48 | 10/10 | 14/20 | 0/2 | 0/1 |
| Qwen4 VLM, ≥2 | 163 | 0.39 | 10/10 | 17/20 | 0/2 | 0/1 |
| Qwen4 VLM, ≥5 | 82 | 0.60 | 10/10 | 14/20 | 0/2 | 0/1 |

The VLM detector (`vlm_detector.py`, 3 parallel requests, ~4 s per frame with the simulator stopped) failed to give parseable JSON on 49 of 646 frames (a missing comma); those frames count as empty. It gives no confidence, so only the sighting count filters it.

The true-pose build is not better, so localisation is not what limits the memory: detection and the near-surface depth point are. OWLv2 calls the reception desk "information desk" (0/20 information-desk objects correct) and never finds the water cooler. Thresholds were chosen on the tour's memory score, not on task results.

## Three paradigms on the same tasks (M1 task set, 2 trials each)

| Condition | Run | Success | Median wall s | Median LLM turns | Stopped (episode) | Stopped while LLM thinks |
|---|---|---|---|---|---|---|
| v2 + oracle memory | `20261212T053406Z_21a68f49` | 12/12 | 32 | 4.5 | 44% | 23% |
| v2 + camera memory, OWLv2 ≥2 sightings | `20261212T074748Z_a93bf2bd` | 4/12 | 38 | 5 | 68% | 20% |
| v2 + camera memory, OWLv2 ≥5 sightings | `20261212T080002Z_41143f9a` | 7/12 | 34 | 4.5 | 63% | 21% |
| v2 + camera memory, Qwen4 VLM ≥5 sightings | `20261212T095905Z_d8268284` | 8/12 | 34 | 5 | 47% | 20% |
| B2 velocity sequences (Qwen4 VLM, Unitree-style) | `b2_20261212T082308Z_945e81` | 3/12 | 280 | 31.5 | 52% | 44% |

Metrics come from `experiments/nav2_agent/compare.py`, computed the same way for every condition from the 10 Hz samples. Simulated time runs slower than wall time; LLM latency is wall time.

- **v2 + camera, failures**: two `info-desk` episodes go to the reception desk because of OWLv2's label; two `water-cooler-far` episodes correctly end with `ask_user` (no water cooler in memory); with ≥2 sightings, four more went to one-off false sofas near the start (the agent picks the nearest).
- **v2 + camera (VLM), failures**: `info-desk` ×2 go to the reception desk (the VLM makes the same label confusion); `water-cooler-far` ×2 drive to a false "water cooler" 18 m from the real one. A wrong memory entry is worse than a missing one: with OWLv2 memory the agent asked the user instead.
- **B2, failures**: six episodes hit the 40-turn limit, five of them after being within 1 m of the target; two said `done` 7 m and 18 m from the target. The robot stood still while the model was generating for 44% of the episode: the model set `observe_after_s` to the plan length almost every time, so plans ended before the next decision. The reflex layer blocked forward motion in most episodes (up to 1,325 control ticks).

Decisions (delegated to Claude, 2026-12-12):
- "information desk" and "reception desk" stay separate classes in scoring (a test of fine-grained grounding); a merged score is reported only as analysis.
- A `verify` tool is added in M3 (toolset `m3`); M1/M2 conditions keep toolset `m1`, so they remain reproducible no-verify baselines.

## M3: exploration, verify, L2–L5 (development set, draft)

Agent toolset `m3` (agent version 0.2.0), on top of M1's tools:

| Tool | What the program does |
|---|---|
| `find {label, near?}` | `near` is an object id or a class; only objects within 2.5 m of it are returned |
| `verify {id}` | must be within 3 m; turn to face the object, take the current frame, ask the VLM which class the centre object is (whole vocabulary or "none"); if not the asked class, the object is removed from memory |
| `explore {}` | the program picks a viewpoint from camera coverage on the Nav2 map (`explore.py`; walls block the view), drives there, looks around at 4 headings; returns new object counts only (the LLM never sees coordinates, NTB-1) |
| `done {id}` | only for a verified object |

Memory is `LiveMemory`: the tour's camera memory (Qwen4 VLM, ≥5 sightings) plus a live map built during the episode by the perception worker (`--detector vlm`), placed with AMCL poses at the frame times (NTB-6). Task set `experiments/nav2_agent/tasks_m3.json` (v0.1.0, 10 tasks, L2–L5) is Claude's draft (SPEC V3 still needs the user's confirmation). Run:

```bash
scripts/navagent_stack.sh <io> --perception-vlm --camera 480x640
/usr/bin/python3 experiments/nav2_agent/run_m3.py --io-dir <io> --memory <tour>/memory_vlm_t0_h5_est.json
```

| Run | Change | Success | L2 | L3 | L4 | L5 |
|---|---|---|---|---|---|---|
| `m3_20261212T102619Z_53eebe` | first version | 4/10 | 2/3 | 2/3 | 0/2 | 0/2 |
| `m3_20261212T111431Z_992ebc` | non-leading verify, `near` radius, stop within 0.6 m | 4/10 | 2/3 | 2/3 | 0/2 | 0/2 |

Same score, different failures. In run 1, three of the six failures were wrong `done`s (a trash bin by the info sign accepted as a water cooler 18 m from the real one, a false shelf, a plant 8 m from the reception desk). In run 2 the only wrong `done` is a real plant that is not next to the reception desk; the other failures end with `give_up` (3) or the turn limit (2). Verify removed 8 false memory entries in run 2 (4 in run 1); every image the verifier saw is saved next to the episode log (`*_verifyN_<id>_{yes,no}.jpg`).

Failure causes in run 2:
- **Robot pinned (4 of 6)**: Nav2 drives the robot into places it cannot leave: an elevator / emergency-exit door frame at (−6.2, −10.5), which is free on the map, and the gap beside a rope-barrier post at (−5.4, 4.3). Afterwards planning, spin and backup all fail ("Collision Ahead"), so every later `go_to` and `explore` fails. The same two places trapped run 1. Exploration never reached a viewpoint for this reason.
- **Perception recall (1)**: the two plants next to the reception desk were never detected in the tour, so "the plant next to the reception desk" has no candidate; the agent verified two false plants (correctly rejected) and finally chose a plant 12 m away.
- **Water cooler (1)**: the only water cooler is outside the toured area; after rejecting the false one the agent gave up instead of claiming success.

Next decisions (change experiment conditions or the map, so they need the user):
- Pinning: add the door frame and the barrier gaps to a Nav2 keepout mask, or report them as a scene limitation.
- Camera memory boxes are a fixed 0.4 m square; the approach pose (0.3–0.5 m from the box) can lie inside a large object. Sizing boxes from the measured width would change the M2 memory.
