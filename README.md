English | [繁體中文](README.zh-TW.md)

# NavAgent

A mobile robot driven by an LLM that starts moving while the model is still thinking and asks the model only once, while checking that the robot heads for the same target as it would without these speedups.

## What this is

NavAgent splits control into two layers: a slow layer, where an LLM picks the target (which object to go to, whether to ask the user), and a fast layer, where [Nav2](https://nav2.org/) drives the robot. Between them sits an execution framework in `navagent/`: it validates every target before Nav2 gets it, can start driving toward the likely target before the model answers, can turn one model answer into all the steps of a task (single-intent mode), and decides when the robot has arrived. Everything runs in Isaac Sim (Office scene, Carter robot); object positions come from the simulator's object list (oracle memory), not from a camera. **There are only simulation results so far; experiments on a real robot have not been done.** This is the system of a master's thesis (in progress).

## Main results

The four groups are multi-turn or single-intent, each either waiting for the model or speculating (driving ahead). L is the model latency added to every call, in simulated seconds. Model: Qwen4-35B-A3B-FP8 ("35B") unless noted. Times are medians in simulated seconds.

| Result | Value | Source |
|---|---|---|
| Episode time ≥ turns × L | v2.3: 324/324 episodes; si9: 216/216 episodes | [v2.3/RESULTS_V23.md](experiments/v2.3/RESULTS_V23.md) (row "§2 structural"; per episode in [results/v23.json](experiments/v2.3/results/v23.json)), [v2.5/RESULTS_r19.md](experiments/v2.5/RESULTS_r19.md) §3, D8 |
| Four groups, L = 4 (si9, 27 episodes each) | single-intent + speculate 13.2 s, single-intent + wait 17.1 s, multi-turn + speculate 20.8 s, multi-turn + wait 25.15 s | [v2.5/RESULTS_r19.md](experiments/v2.5/RESULTS_r19.md) §3 |
| Four groups, L = 8 | 17.05 s, 21.1 s, 32.85 s, 37.15 s (same order) | same, §3 |
| Target sequence same as multi-turn + wait | each of the other three groups: 27/27 at L = 4 and 27/27 at L = 8 | same, §3, D2 |
| New tasks (bank12b): same first target | 85/85 pairs in which both groups sent a target | [v2.5/RESULTS_r21.md](experiments/v2.5/RESULTS_r21.md) §3.1 |
| 4B model (Qwen3.5-4B), single-intent: successes | 27/27 at L = 4; 27/27 without added latency | [v2.5/RESULTS_r20.md](experiments/v2.5/RESULTS_r20.md) §4 |
| Colloquial sentences: correct target (of 171) | Chinese: 35B single-intent 131, 35B multi-turn first turn 128, keyword rule 99; English translation: 124, 115, 63 | [v2.5/colloquial/RESULTS_colloquial.md](experiments/v2.5/colloquial/RESULTS_colloquial.md) §2 |

Limits: one scene, one robot, simulation only. When an instruction names something the system has no label for, single-intent mode does not ask a clarifying question; it refuses or sends a guessed target ([RESULTS_colloquial.md](experiments/v2.5/colloquial/RESULTS_colloquial.md) §6). All rows of the thesis evidence, with their limits, are in [v2.5/SUMMARY_P4.md](experiments/v2.5/SUMMARY_P4.md).

## Try it: chat demo (`navagent-chat`; no simulator, no ROS)

What one command installs: `navagent-chat` (type to talk to the robot; built-in mock backend: a made-up 16 m x 10 m room with timed driving) and `navagent-doctor` (environment check). Python 3.10+ standard library only.

What it cannot install: Isaac Sim, the scene and robot assets, ROS 2/Nav2, a large model or its weights. For the real simulator follow [REPRODUCE.md](REPRODUCE.md). You can try it without any model: `--model rules` picks targets with the experiments' keyword rule (rule mode, not a language model). A language model needs an OpenAI-compatible endpoint (local vLLM, Ollama, or a hosted service); the API key is read only from an environment variable (default name `NAVAGENT_API_KEY`).

Four ways (all pinned to the release tag `navagent-2.5.3`):

```bash
# a. pipx, one line: pipx manages the virtual environment; needs pipx and git
pipx install "git+https://github.com/rennn0223/NavAgent@navagent-2.5.3"

# b. download and run in one line: install.sh creates ~/.local/share/navagent/venv and links two commands in ~/.local/bin
curl -fsSL https://raw.githubusercontent.com/rennn0223/NavAgent/navagent-2.5.3/install.sh | bash

# c. download, read, then run (recommended the first time)
curl -fsSLO https://raw.githubusercontent.com/rennn0223/NavAgent/navagent-2.5.3/install.sh
less install.sh
bash install.sh --dry-run      # only lists what it would do and where
bash install.sh

# d. uv, one line: uv manages the environment and, if needed, downloads its own Python 3.12; needs uv and git
uv tool install --python 3.12 "git+https://github.com/rennn0223/NavAgent@navagent-2.5.3"
```

Optional, for Chinese users: the model sometimes answers in Simplified Chinese. With the optional package [OpenCC](https://github.com/BYVoid/OpenCC) (pinned 1.4.2, Apache-2.0, dictionary based and offline) the chat shows the model's questions in Traditional Chinese with Taiwan phrasing when you type Chinese; English input is shown as is, and logs keep the model's original text. It is the only third-party package and it is not installed by default: `pipx install "navagent[zh] @ git+https://github.com/rennn0223/NavAgent@navagent-2.5.3"`, or for install.sh the line `navagent-doctor` prints (`<venv>/bin/python -m pip install OpenCC==1.4.2`). Without it, nothing breaks; the text stays as the model wrote it.

Differences: a needs pipx and git; remove with `pipx uninstall navagent`. b and c need `curl` and either a Python 3.10+ (with the venv module) or uv; remove with `bash install.sh --uninstall`. b hands a script from the network straight to the shell; you see only the plan it prints. c lets you read the script first. d needs uv and git; remove with `uv tool uninstall navagent` (a Python that uv downloaded stays: `uv python uninstall 3.12`). a and d also install the v1 command `ros2-agent`.

**When the system Python is too old** (for example the 3.9 that macOS ships), `install.sh` does not stop at `python3`. It uses the first that works: `--python PATH` (must be 3.10+, otherwise it stops); `python3`, `python3.13`, `python3.12`, `python3.11`, `python3.10` on PATH; if [uv](https://docs.astral.sh/uv/) is on PATH, a Python 3.10+ that uv already has (`uv python find`); and last, still with uv, a standalone Python 3.12 that uv downloads. The download is listed as step 0 of the plan, `--dry-run` never performs it, and it runs only after you confirm, before the environment is created. It goes into uv's own folder, needs no sudo and does not touch the system Python; `install.sh --uninstall` does not remove it, `uv python uninstall 3.12` does. The plan's first line says where the Python comes from. `--no-uv` turns both uv steps off. With no usable Python and no uv the script exits with code 1 and says which `python3` it found and the two ways forward: install uv and run it again, or install Python 3.10+ yourself and pass `--python`. It never installs uv or Python for you.

`install.sh` uses no sudo, changes no system packages, downloads no model weights, starts no services and collects no usage data. Options: `--prefix`, `--bin-dir`, `--yes`, `--python`, `--no-uv`, `--with-ros` (only checks for ROS 2 Jazzy and Nav2; installs nothing), `--uninstall`. Linux is supported. If the command folder (`~/.local/bin`) is not on your PATH, the script ends by printing two lines for your shell (zsh or bash): one to use the commands in the current terminal and one that adds the folder for new terminals. It does not edit your shell's startup files itself.

macOS: **verified** (2026-12-20, by the user on their MacBook) under these conditions: macOS 26.6 (build 25G72), Apple silicon (arm64), uv from Homebrew, the system Python 3.9, way c with `install.sh` from releases 2.5.2 and 2.5.3 (dry run, then install; uv downloaded Python 3.12), `navagent-doctor --model rules`, and a rule-mode conversation (`--backend mock --model rules`) including `/stop` while driving. The built-in `/usr/bin/python3` is 3.9, too old, so install uv first (`brew install uv`, or the official installer `curl -LsSf https://astral.sh/uv/install.sh | sh`), then use way c (with `--dry-run` first). **Not verified on macOS:** Intel Macs, way a (pipx), way d (uv tool), and connecting a language model.

After installing, try rule mode first (no model service needed):

```bash
navagent-doctor --model rules
navagent-chat --backend mock --model rules        # every answer says "rule mode, not a language model"
```

Rule mode knows only class keywords (sofa, table, water cooler, ...). A sentence like "I want some water" gets "rule mode does not understand this sentence; a language model can handle it"; nothing is guessed. To connect a language model:

```bash
navagent-doctor --endpoint <OpenAI-compatible URL> --model <name>
navagent-chat --backend mock --endpoint <URL> --model <name>                      # local vLLM (same request body as the experiments)
navagent-chat --backend mock --endpoint <URL> --model <name> --api-style openai   # other OpenAI-compatible services
```

**Model on another machine** (for example a GPU server you can already log in to with SSH): keep the model server listening only on that machine's `127.0.0.1` and reach it through an SSH tunnel from your own computer.

```bash
# terminal 1, on your computer: forward local port 8001 to port 8001 on the server's own 127.0.0.1 (-N: no remote command)
ssh -N -L 8001:127.0.0.1:8001 <user>@<server>
# terminal 2, on your computer: the endpoint is now local
navagent-doctor --endpoint http://127.0.0.1:8001/v1 --model <name>
navagent-chat --backend mock --endpoint http://127.0.0.1:8001/v1 --model <name>
```

Why a tunnel instead of opening the port: an OpenAI-compatible server such as vLLM usually has no login of its own, so anyone who can reach its port can use the model. With the tunnel the port is never exposed on the network, no firewall rule changes, the traffic is encrypted, and only people who can log in with SSH get in; closing the `ssh` command closes the access. If port 8001 is already taken on your computer, pick another local port (`-L 18001:127.0.0.1:8001`, then `http://127.0.0.1:18001/v1`). `<name>` is the `id` that the server lists at `/v1/models`; `navagent-doctor` shows it.

Usage and a sample session: [navagent/README.md](navagent/README.md#chat-front-end-navagent-chat).

## Reproduction and the thesis version

**Thesis experiments:** the version that corresponds to the thesis experiments is tag [`sim-freeze-2026-12-18`](https://github.com/rennn0223/NavAgent/tree/sim-freeze-2026-12-18) (simulation frozen 2026-12-18, environment v1.8; see [experiments/FREEZE.md](experiments/FREEZE.md)). It holds every simulation result together with its task sets, predictions and scoring rules; each round also records the exact commit it ran in its manifest. Work after that tag is offline analysis, marked post hoc, and the offline colloquial-sentence test, whose sentences and answers were frozen separately in commit 0d3ecc2.

- [REPRODUCE.md](REPRODUCE.md): recompute the results from the committed data, rerun the offline tests, or rebuild the full simulation.
- [experiments/README.md](experiments/README.md): index from thesis chapters and propositions to folders, prediction files and result files.
- [docs/TOOL_OUTPUT_AUDIT.md](docs/TOOL_OUTPUT_AUDIT.md): which tool outputs change with the robot's position or with time, and how they differ between waiting and speculating.

## How the method can be checked

Each round's predictions were committed with their SHA-256 before the first episode; later corrections go into separate errata files and the original is not edited. Predictions that missed are published next to the hits (for example D6 at L = 8 in [RESULTS_r19.md](experiments/v2.5/RESULTS_r19.md)). Per-episode data of rounds 19–22 are in the repo and the result tables can be recomputed with Python alone ([REPRODUCE.md](REPRODUCE.md) §1); raw episode logs are not published, and the final test set and the colloquial scoring also need the simulator's object list.

## Repository layout

| Path | Contents |
|---|---|
| `navagent/` | v2 system: agent loop and tools, target validation, Nav2 adapter, chat front end |
| `experiments/` | runners, task sets, predictions, results ([index](experiments/README.md)) |
| `scripts/`, `USD/` | Isaac Sim scripts (simulator, perception) and the scene file |
| `tests/` | unit tests (fakes only; no model, ROS 2 or simulator) |
| `docs/` | v2 rules ([RULES_v2.md](docs/RULES_v2.md)), audits, proposals; v1 documents in `docs/v1/` |
| `install.sh` | installer for the chat demo |
| `ros2_agent/`, `data/` | v1 preview-only POC and its evaluation set (frozen) |

## Earlier version v1 (`ros2_agent/`)

The repo started as a preview-only POC: natural language → one model decision → deterministic validation → ROS 2 command preview; no command is ever executed. It is frozen. Its description, usage and fixed evaluation are in [docs/v1/README.md](docs/v1/README.md); specification [docs/v1/SPEC.md](docs/v1/SPEC.md), reviews [docs/reviews/](docs/reviews/) and [docs/v1/CODE_REVIEW.md](docs/v1/CODE_REVIEW.md). The vision-only step-by-step experiment that preceded v2 is in [experiments/vision_nav/](experiments/vision_nav/README.md).

## License

Licensed under the [MIT License](LICENSE).
