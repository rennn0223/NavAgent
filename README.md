English | [繁體中文](README.zh-TW.md)

# ROS 2 Agent 0.2.0

The specification is in [docs/v1/SPEC.md](docs/v1/SPEC.md); review records are in [docs/reviews/](docs/reviews/) and [docs/v1/CODE_REVIEW.md](docs/v1/CODE_REVIEW.md) (written in Traditional Chinese).

**Thesis experiments:** the version that corresponds to the thesis experiments is tag [`sim-freeze-2026-12-18`](https://github.com/rennn0223/NavAgent/tree/sim-freeze-2026-12-18) (simulation frozen 2026-12-18, environment v1.8; see [experiments/FREEZE.md](experiments/FREEZE.md)). It holds every simulation result together with its task sets, predictions and scoring rules; each round also records the exact commit it ran in its manifest. Work after that tag is offline analysis, marked post hoc, and the offline colloquial-sentence test, whose sentences and answers were frozen separately in commit 0d3ecc2. To recompute the results, see [REPRODUCE.md](REPRODUCE.md); the index of experiments is [experiments/README.md](experiments/README.md).

> **Two parts.** This README describes v1, the preview-only POC in `ros2_agent/`. The v2 system in `navagent/` (thesis, SPEC Part IV) executes goals through Nav2 in Isaac Sim; see [navagent/README.md](navagent/README.md). The vision-only step-by-step experiment that preceded it is in [experiments/vision_nav/](experiments/vision_nav/README.md).

Natural language → a single model decision → deterministic validation → ROS 2 command preview. **No command is ever executed**: it does not start ROS 2, control a robot, or start a model. Python 3.10+, with no third-party runtime dependencies.

## Installing the chat demo (v2 `navagent-chat`; no simulator, no ROS)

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

macOS: **verified** (2026-12-20, by the user on their MacBook) under these conditions: Apple silicon (arm64), uv from Homebrew, the system Python 3.9, way c with `install.sh` (dry run, then install; uv downloaded Python 3.12), `navagent-doctor --model rules` and a rule-mode conversation (`--backend mock --model rules`). The built-in `/usr/bin/python3` is 3.9, too old, so install uv first (`brew install uv`, or the official installer `curl -LsSf https://astral.sh/uv/install.sh | sh`), then use way c (with `--dry-run` first). **Not verified on macOS:** Intel Macs, way a (pipx), way d (uv tool), and connecting a language model.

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

## Running

From the project root:

```bash
python3 -m ros2_agent --help
python3 -m unittest discover -s tests -v
python3 -m ros2_agent --check-validation
python3 -m ros2_agent --doctor
python3 -m ros2_agent
```

Interactive commands: `/doctor`, `/model`, `/model <model name>`, `/help`, `/exit`. `/model` only switches the request settings for the current service; the service type and endpoint are switched with launch arguments. It never runs pull, serve or a model start. Each input is an independent request — for example "go to the kitchen, then home, then the kitchen again"; a follow-up such as "go there again" does not inherit the previous task.

```bash
python3 -m ros2_agent --prompt '列出 ROS 2 節點'   # "List ROS 2 nodes"
python3 -m ros2_agent --provider ollama --doctor
python3 -m ros2_agent --provider ollama --prompt 'Go to kitchen then home'
python3 -m ros2_agent --provider openai --endpoint https://your-compatible-service/v1 --model your-model
```

For APIs that need authentication, set the `ROS2_AGENT_API_KEY` environment variable; it is used only for the Authorization header. Do not put credentials in the endpoint, model name, natural-language input or fixtures. Endpoints containing credentials or a query string are rejected. Model HTTP requests do not use environment proxies such as `http_proxy` / `https_proxy` and do not follow redirects (3xx is treated as an error), so Authorization is only ever sent to the configured endpoint; services reachable only through a proxy are not supported yet. Timeouts and connection failures are reported separately.

Defaults — vLLM: `http://127.0.0.1:8001/v1`, `nvidia/Qwen3.8-Flash-Next-FP4-Local`; Ollama: `http://127.0.0.1:11439`, `qwen3.6:35b`. Overridable with `--endpoint`, `--model`, `--timeout`, `--max-tokens`, `--registry`, `--fixture`, `--log-dir`.

Sampling parameters are always set explicitly on the command line: `--temperature`, `--top-p`, `--top-k`, `--min-p`, `--presence-penalty`, `--repetition-penalty`, `--seed`; the program has no built-in recommended values. Unset parameters are not sent (the server or Modelfile defaults then apply, and the request body faithfully records that they were not sent). `--evaluate` requires the first six to all be set; if any is missing it refuses to run and lists the missing parameters (exit code 64). Thinking is off by default and always sent explicitly: vLLM gets `chat_template_kwargs.enable_thinking`, Ollama gets `think`; add `--think` to turn it on. For vLLM, `top_k`, `min_p` and `repetition_penalty` are sent as top-level fields; for Ollama, parameters go into `options`, with `repetition_penalty` mapped to `repeat_penalty`. In environments with setuptools you can also `python3 -m pip install -e .` and use `ros2-agent`.

Before starting a local model, the operator must re-check the model metadata, available GPU/shared memory and the load state of both services. `/doctor` only reads the current service's model list, Ollama's loaded-model list and the host's available memory; when GPU memory cannot be confirmed it is explicitly reported as unknown and must not be taken as permission to load a model. The POC never loads models. For Ollama it first checks `/api/tags` and `/api/ps`, and only sends inference to a target model that is already loaded, to avoid an unchecked auto-load through chat; this check is timed outside model latency and recorded separately as `preflight_latency_seconds`, so model latency stays comparable across the two services. `/doctor` keeps Ollama's `digest` and vLLM's `root` to confirm model identity. Concurrent loading and load-state races in external services are managed by the operator; never load both model stacks at once without checking. Cloud-compatible APIs need no local GPU.

## Tools and boundaries

`ros2_agent/resources/tools.json` defines each capability, input schema, output description, preconditions and command mapping; `environment.json` is a trusted synthetic fixture, not real sensor observations.

| Tool ID | Capability | Command mapping |
| --- | --- | --- |
| list_nodes | List nodes | ros2 node list |
| list_topics | List topics and types | ros2 topic list -t |
| get_robot_pose | Read the robot pose in the map frame (TF: map → base_link) | ros2 run tf2_ros tf2_echo map base_link |
| get_navigation_status | Read the current navigation goal status once (executing, succeeded, aborted, etc.) | ros2 topic echo /navigate_to_pose/_action/status --once |
| navigate_to_waypoint | Navigation proposal to a single named place | ros2 action send_goal /navigate_to_pose nav2_msgs/action/NavigateToPose … |

The navigation targets are currently `home`, `kitchen` and `office`, with Chinese aliases 「家」「廚房」「辦公室」 (stored in the fixture's `aliases` and visible to the model; the validator only accepts the English keys). Coordinates and poses come from the fixture, and the model's only motion parameter is the waypoint. Navigation requires fixture `localized=true`, `navigation_ready=true` and an existing target. There are no tools for battery, obstacles, speed, arbitrary coordinates, relative motion, conditional tasks, cancelling navigation or a manipulator; if a task needs a missing capability, the model must answer UNSUPPORTED rather than doing part of it; if the requested place is not in the list, the model must answer CLARIFICATION and list the available places.

**What the model can see**: each tool exposes only `id`, `description`, `input_schema` and `output_description`; the environment exposes only `fixture_id`, `source`, `robot`, and each waypoint's English key and aliases. Preconditions, command mappings, localization and navigation state, frame/topic/action names and coordinates are used only by the program and checked by the validator — the model never sees them. The system prompt is written in English and asks the model to write its message in the user's input language. The full arm A system prompt is stored in `tests/snapshots/system_prompt_A.txt`, and tests compare it verbatim.

`--knowledge <file path>` appends that file's content to the end of the system prompt as a `<ros2_knowledge>` block (arm B); without it, there is no such block (arm A). Each log's request event records `arm` and `knowledge_sha256`.

A sequence is only the proposed order of operations and keeps repeated targets; this version has no navigation-completion monitoring or task scheduling. The navigation message structure follows [Nav2 NavigateToPose](https://api.nav2.org/actions/humble/navigatetopose.html), and the CLI mapping follows the [ROS 2 action CLI definition](https://github.com/ros2/ros2_documentation/blob/rolling/source/ROS-Framework/interfaces/actions/Working-with-actions/Understanding-ROS2-Actions/Understanding-ROS2-Actions.rst). Goals use YAML in JSON form as a single shell-quoted argv token; the program never calls a shell or subprocess to execute a preview.

## Decisions and trust boundary

The model returns strict JSON:

```json
{"decision":"TOOL_CALL","calls":[{"tool_id":"navigate_to_waypoint","arguments":{"waypoint":"kitchen"}}],"message":"Proposal to navigate to the kitchen"}
```

Four decisions: TOOL_CALL, CLARIFICATION, UNSUPPORTED, NO_TOOL. Anything other than TOOL_CALL must have `calls=[]`; TOOL_CALL needs at least one operation, up to 32. `message` plays no part in command generation. An unknown tool, a wrong argument type, extra fields, a failed precondition, insufficient environment or any illegal operation rejects the whole proposal — no partial commands are shown. JSON fences, duplicate JSON keys and non-finite numbers are not accepted. Truncated replies are never accepted, even if they contain parseable JSON.

Each request records `model_decision` (the decision the model proposed; null if unparseable) separately from `system_status` (the processing status determined by the program), plus a reason code. In single-request mode (`--prompt`) the exit code follows `system_status`:

| `system_status` | Meaning | Exit code |
| --- | --- | --- |
| ACCEPTED | TOOL_CALL and everything passed validation; preview shown | 0 |
| NO_ACTION | Not TOOL_CALL and the contract is valid | 0 |
| REJECTED | TOOL_CALL with a valid contract but failed validation (e.g. `UNKNOWN_TOOL`, `PRECONDITION_FAILED:localized`) | 1 |
| CONTRACT_ERROR | Unparseable or violates the envelope contract (e.g. `INVALID_JSON`, `CALLS_NOT_EMPTY`) | 1 |
| TRUNCATED | The model stopped at the output limit | 1 |
| TIMEOUT / PROVIDER_ERROR | Model service timed out / connection or response error | 2 |
| INTERNAL_ERROR / AUDIT_ERROR | Internal program error / log write failure | 3 |
| CANCELLED | Ctrl-C during processing; interactive mode keeps waiting for the next request | 130 |

Validation errors only show the reason code and field names defined by the schema; key names supplied by the model are never echoed.

`contracts.py` defines the JSON contracts; `providers.py` provides a unified `propose(messages, schema)` and HTTP adapters; `harness.py` handles the single call and logging; `validation.py` validates and maps; `cli.py` is the text interface; `evaluation.py` scores independently. The harness does not depend on the CLI or the ROS runtime.

Tools can be added directly as registry entries without rewriting the CLI or harness. The schema supports object, array, string, boolean, number and integer, plus properties, required, additionalProperties=false, items, enum, minLength, maxLength, maxItems, minimum and maximum; unsupported keywords raise an error at load time rather than being silently ignored. Preconditions support strict equals on a fixture path, or contains_argument (a dictionary contains the argument key). A command mapping is an argv list; whole-string `{arguments.name}` and `{environment.path}` are trusted mapping references; a `$waypoint` path segment uses the validated argument as a dictionary key. JSON objects are serialized into a single token. At startup it checks that every `{environment.path}` exists in the fixture, that `{arguments.name}` is used only for parameters whose schema has an `enum` (so free model text never reaches argv), and that all fixture numbers are finite; otherwise it refuses to start. The registry and fixture are trusted configuration maintained by developers and cannot be overridden by the model.

Passing validation only means the defined structure and preconditions are satisfied; it does not guarantee that the model understood correctly, that the environment is safe, or that the task is done. CLI tool previews do not show the model's free-text explanation; for other decisions a program-generated label is shown first (such as `模型回覆（需要澄清）：`, "Model reply (clarification needed):"), followed by the model's message, whose content still needs evaluation by semantic tests. Model text is always filtered before display: Unicode control and format characters (ESC, CR, Backspace, C1, bidi overrides, etc.) and line/paragraph separators are replaced with `�`, keeping only newlines; text over 500 characters is truncated; each line is prefixed with `  │ `, so the model cannot clear the screen, rewrite the cursor line, or pose as a system message. The last line of every response is always a program-generated status line, for example `[ACCEPTED] 僅預覽，未執行` ("preview only, not executed"), `[NO_ACTION] 未執行任何操作` ("no operation executed"), `[REJECTED] 提案未通過驗證 — 未執行` ("proposal failed validation — not executed").

## Logs

Default directory `logs/`; each request creates one `<UTC yyyymmddTHHMMSSZ>_<uuid4>.jsonl`. Files are created exclusively with permissions 0600; events are appended, flushed and fsynced one by one, and original records are never overwritten. If the log file cannot be created, the model is not called and the status is AUDIT_ERROR. The normal CLI hides raw replies and traces.

**Write before display**: the text the user sees is produced by the harness, written first as a `display` event and then a `summary` (the commit marker, containing `system_status`, `model_decision` and `stages_completed`); only after both are synced does the CLI print. If any event fails to write, processing stops and the screen only shows `[AUDIT_ERROR] 紀錄不完整，結果不予顯示` ("record incomplete, result not shown"; exit code 3 in single-request mode), with the original status kept in the result's `underlying_status`; interactive mode does not exit and you can enter the next request. A record without a `summary` is always treated as incomplete.

Events include request (the actual full messages and their SHA-256, schema, user input, model settings, and the request body actually sent — without messages and without keys), visible_raw_response, raw_tool_proposal (raw visible text), parsed_proposal (when parseable), validation_result, command_preview, error (when an error occurs), display (the full text the user saw) and summary (status, latency/usage, events written). Replies are logged before parsing; when there is no reply there is no raw response to keep, so error and summary are retained. Unknown usage is recorded explicitly as `unknown`. There are no automatic retries, and model proposals are never downgraded or patched. From API replies, only visible content, finish reason and token usage are kept (for vLLM all numeric fields plus `prompt_tokens_details`), along with Ollama's `*_count` / `*_duration` timing fields (including `load_duration`, to tell afterwards whether a load was triggered) and the model name in the response; thinking, reasoning_content, HTTP headers, service error bodies and credentials are excluded. Unexpected errors record only a safe type and summary. Logs contain user input; manage their retention yourself.

## Fixed evaluation

`data/evaluation.json` (v0.3.0) is maintained separately from the prompt and is the single source of expected answers: 45 semantic cases (25 Chinese, 20 English; 27 TOOL_CALL, 7 CLARIFICATION, 8 UNSUPPORTED, 3 NO_TOOL, of which 3 use `environment_patch` to set "not localized" and expect REJECTED), plus 22 valid/invalid validation cases. Each semantic case has `split`, `lang`, `category`, `scored`, `environment_patch`, `acceptable_alternatives` and an `expected` that includes `system_status`. The dataset must be committed before any run that uses it, and a run's expected answers must not be changed after seeing model output. Unit tests use a controllable model stand-in, and stand-in results are never treated as real model accuracy.

```bash
python3 -m ros2_agent --check-validation
# Fill in <value> with the model card's non-thinking recommended values
SAMPLING="--temperature <value> --top-p <value> --top-k <value> --min-p <value> --presence-penalty <value> --repetition-penalty <value>"
python3 -m ros2_agent --evaluate --max-tokens 2048 $SAMPLING \
  --git-commit "$(git rev-parse HEAD)" \
  --git-dirty "$([ -z "$(git status --porcelain)" ] && echo false || echo true)"
python3 -m ros2_agent --provider ollama --evaluate --max-tokens 2048 $SAMPLING --git-commit "$(git rev-parse HEAD)" --git-dirty false
```

Each evaluation calls the model once per sample with no retries; `--cases` selects a dataset path. Before comparing runs, confirm the fixed items in the manifest (dataset, prompt, sampling parameters, output limit) match.

**Run directory**: each `--evaluate` creates `runs/<UTC yyyymmddTHHMMSSZ>_<8 chars>/` (changeable with `--runs-dir`) and writes, in order:

- `manifest.json` (written first): model settings and actual sampling parameters, thinking switch, dataset SHA-256, full system prompt, tools and environment content, knowledge content and SHA-256, context hash per arm, trials, `order_seed` and the full sample order, `git_commit` / `git_dirty` (`unknown` if not provided), scorer version and start time.
- `requests/`: one log file per request (including warm-up).
- `summary.json` (written last): `run_status`, `formal`, all metrics and per-sample results; also written if stopped midway, marked `INCOMPLETE`.

The package never calls git or subprocess; the commit and working-tree state are passed in by the user with `--git-commit` and `--git-dirty`. `formal` is `true` only when the run is `COMPLETE`, a commit is provided, `git_dirty=false` and all sampling parameters are set.

**Samples and order**: with `--knowledge`, arm A (no knowledge) is compared with arm B (with knowledge); otherwise only A runs. Each case × each arm × `--trials` (default 3) forms the samples, which are shuffled with `--order-seed` (default 0) and run in order; the same seed gives the same order. Before the formal samples, one warm-up request (`Warm-up request. Reply with NO_TOOL.`, arm A) is sent and not scored. A case's `environment_patch` shallowly overrides the fixture for that sample. Cases with `scored: false` still run and stay in per-sample results but are not counted in metrics. (`--seed` is the sampling seed sent to the model and is unrelated to ordering.)

**Scoring**: the raw proposal is compared with the expected answer; matching the expected answer or any `acceptable_alternatives` counts as a pass. Each arm reports: Decision Accuracy (also broken down by expected decision), Exact Call Match and Tool Sequence Match (for cases expecting TOOL_CALL), Contract Compliance, `status_counts`, and End-to-End Success (`system_status` matches the expectation; for ACCEPTED/REJECTED the calls must also match, for NO_ACTION the decision must match). There is also the pass count out of k per case, pass^k (share of cases passing all k times), and, with two arms, the paired difference (number of cases where A passed all and B did not, and vice versa). Every rate comes with numerator and denominator; when the denominator is 0, the rate is null. CONTRACT_ERROR, TRUNCATED, TIMEOUT, PROVIDER_ERROR, INTERNAL_ERROR, AUDIT_ERROR and CANCELLED all count as misses and stay in the denominator; an illegal proposal earns no End-to-End credit just because it was blocked. Validator accept/reject rates are computed from separate fixed proposals.

`contract_compliance` = (ACCEPTED + NO_ACTION + REJECTED) ÷ (those three + CONTRACT_ERROR + TRUNCATED). Pressing Ctrl-C during evaluation, or failing to create a log file, stops it immediately with `run_status` = `INCOMPLETE` and exit code 1 for `--evaluate`; a normal finish is `COMPLETE` with exit code 0. Evaluation checks that the last event of every record is `summary`; records where it is not are counted in `audit_incomplete`.

Reports separate first_request from subsequent_request, with **cold_start=unknown**: the first request does not prove a cold start. Cold-start experiments require the operator to control the service lifecycle after checking memory and services, and to keep external evidence. Model latency is reported separately from total latency including log I/O; usage is kept per sample and missing values are never fabricated. vLLM/OpenAI use JSON object mode and Ollama uses JSON mode; the same JSON contract is placed in the prompt for both. Comparisons between the two model/service configurations cannot be attributed directly to the inference framework.

## Verification status

Offline tests cover the CLI, tool extension, schema, preconditions, ordering and repeated targets, proposal truncation, no-retry on errors, raw records, absence of multi-turn state, provider adapters and independent scoring. The two provided local endpoints were not reachable during this environment check, so no real model inference or comparison results have been obtained yet; offline tests are not treated as completing the semantic Definition of Done. No ROS 2 command has been executed.

## License

Licensed under the [MIT License](LICENSE).
