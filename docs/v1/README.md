English | [繁體中文](#ros-2-agent-020繁體中文)

> This file holds the description of v1, the preview-only POC in `ros2_agent/` (frozen). It was the repo's home page until 2026-12-23 and was moved here unchanged; only relative links were adjusted to the new folder. The v2 system (thesis) is described on the [home page](../../README.md).
> 本檔是 v1（`ros2_agent/` 的僅預覽 POC，已凍結）的說明，2026-12-23 以前是 repo 首頁，原文移到這裡，只調整了相對連結。v2（論文系統）見[首頁](../../README.zh-TW.md)。

# ROS 2 Agent 0.2.0

The specification is in [docs/v1/SPEC.md](SPEC.md); review records are in [docs/reviews/](../reviews/) and [docs/v1/CODE_REVIEW.md](CODE_REVIEW.md) (written in Traditional Chinese).

> **Two parts.** This README describes v1, the preview-only POC in `ros2_agent/`. The v2 system in `navagent/` (thesis, SPEC Part IV) executes goals through Nav2 in Isaac Sim; see [navagent/README.md](../../navagent/README.md). The vision-only step-by-step experiment that preceded it is in [experiments/vision_nav/](../../experiments/vision_nav/README.md).

Natural language → a single model decision → deterministic validation → ROS 2 command preview. **No command is ever executed**: it does not start ROS 2, control a robot, or start a model. Python 3.10+, with no third-party runtime dependencies.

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

---

# ROS 2 Agent 0.2.0（繁體中文）

規範見 [docs/v1/SPEC.md](SPEC.md)，審查紀錄見 [docs/reviews/](../reviews/) 與 [docs/v1/CODE_REVIEW.md](CODE_REVIEW.md)。

> **本 repo 有兩部分。** 本文件說明 v1：`ros2_agent/` 的僅預覽 POC。v2 系統在 `navagent/`（碩士論文，SPEC Part IV），會透過 Nav2 在 Isaac Sim 中實際執行目標，見 [navagent/README.md](../../navagent/README.md)。v2 之前的純視覺逐步導航實驗在 [experiments/vision_nav/](../../experiments/vision_nav/README.md)。

自然語言 → 單次模型決策 → 確定性驗證 → ROS 2 指令預覽。**所有指令尚未執行**；不啟動 ROS 2、不控制機器人、不啟動模型。Python 3.10+，執行時無第三方相依套件。

## 執行

在專案根目錄：

```bash
python3 -m ros2_agent --help
python3 -m unittest discover -s tests -v
python3 -m ros2_agent --check-validation
python3 -m ros2_agent --doctor
python3 -m ros2_agent
```

互動指令：`/doctor`、`/model`、`/model 模型名稱`、`/help`、`/exit`。`/model` 只切換目前服務的請求設定；服務類型及 Endpoint 用啟動參數切換。不會執行 pull、serve 或模型啟動。每筆輸入為獨立要求，例如「去廚房，再回家，再去廚房」；後續的「再去那裡」不會繼承上一筆任務。

```bash
python3 -m ros2_agent --prompt '列出 ROS 2 節點'
python3 -m ros2_agent --provider ollama --doctor
python3 -m ros2_agent --provider ollama --prompt 'Go to kitchen then home'
python3 -m ros2_agent --provider openai --endpoint https://your-compatible-service/v1 --model your-model
```

需要驗證的 API 可設定 `ROS2_AGENT_API_KEY` 環境變數，僅用於 Authorization Header。不要把憑證放進 Endpoint、模型名稱、自然語言輸入或 Fixture。帶帳密或 Query 的 Endpoint 會被拒絕。模型 HTTP 請求不使用 `http_proxy`／`https_proxy` 等環境變數 proxy，也不跟隨 redirect（3xx 視為錯誤），因此 Authorization 只會送到設定的 Endpoint；需要經過 proxy 才能連到的服務目前不支援。逾時與連線失敗會分別回報。

預設 vLLM：`http://127.0.0.1:8001/v1`，`nvidia/Qwen3.8-Flash-Next-FP4-Local`；Ollama：`http://127.0.0.1:11439`，`qwen3.6:35b`。可覆寫 `--endpoint`、`--model`、`--timeout`、`--max-tokens`、`--registry`、`--fixture`、`--log-dir`。

取樣參數一律由命令列明確指定：`--temperature`、`--top-p`、`--top-k`、`--min-p`、`--presence-penalty`、`--repetition-penalty`、`--seed`；程式不內建任何建議值。未設定的參數不會送出（此時套用服務端或 Modelfile 預設，request body 會如實記錄未送出）。`--evaluate` 要求前六項全部設定，缺少任一項即拒絕執行並列出缺少的參數（exit code 64）。thinking 預設關閉且一律明確送出：vLLM 送 `chat_template_kwargs.enable_thinking`，Ollama 送 `think`；加 `--think` 才開啟。vLLM 的 `top_k`、`min_p`、`repetition_penalty` 以頂層欄位送出；Ollama 的參數放在 `options`，`repetition_penalty` 對應 `repeat_penalty`。已安裝 setuptools 的環境亦可 `python3 -m pip install -e .`，使用 `ros2-agent`。

啟動本地模型前，由操作者重新確認模型 Metadata、可用 GPU/共享記憶體及兩個服務的載入狀態。`/doctor` 只讀取目前服務的模型清單、Ollama 已載入清單及主機可用記憶體；GPU 記憶體無法確認時明確為 unknown，不能當作模型載入許可。POC 不執行模型載入。Ollama 先檢查 `/api/tags`、`/api/ps`，僅對已載入的目標模型提出推論，避免未檢查就透過 chat 自動載入；這段檢查在模型延遲的計時之外，另記為 `preflight_latency_seconds`，讓兩種服務的模型延遲可比較。`/doctor` 會保留 Ollama 的 `digest` 與 vLLM 的 `root`，用來確認模型身分。外部服務的並行載入與載入狀態競態由操作者管理；不得未經檢查同時載入兩套模型。雲端相容 API 不需本地 GPU。

## 工具及邊界

`ros2_agent/resources/tools.json` 先定義能力、Input Schema、Output Description、Preconditions、Command Mapping；`environment.json` 為可信的合成 Fixture，並非實際感測器觀察。

| Tool ID | 能力 | 指令映射 |
| --- | --- | --- |
| list_nodes | 列出節點 | ros2 node list |
| list_topics | 列出話題與型別 | ros2 topic list -t |
| get_robot_pose | 讀取機器人在 map 座標系的位姿（TF：map → base_link） | ros2 run tf2_ros tf2_echo map base_link |
| get_navigation_status | 讀取一次目前導航目標的狀態（執行中、成功、中止等） | ros2 topic echo /navigate_to_pose/_action/status --once |
| navigate_to_waypoint | 單一命名地點導航提案 | ros2 action send_goal /navigate_to_pose nav2_msgs/action/NavigateToPose … |

導航目標目前為 `home`、`kitchen`、`office`，中文別名分別為「家」「廚房」「辦公室」（存在 Fixture 的 `aliases`，模型看得到；驗證器只接受英文鍵）；座標與姿態由 Fixture 提供，模型唯一動作參數為 waypoint。導航要求 Fixture `localized=true`、`navigation_ready=true`，且目標存在。沒有電池、障礙物、速度、任意座標、相對移動、條件任務、取消導航或機械臂工具；任務若需要缺少的能力，模型應回 UNSUPPORTED，不能只做部分；指定的地點不在清單中時，模型應回 CLARIFICATION 並列出可選地點。

**模型看得到什麼**：每個工具只有 `id`、`description`、`input_schema`、`output_description`；環境只有 `fixture_id`、`source`、`robot`，以及每個 waypoint 的英文鍵與別名。前置條件、指令映射、定位與導航狀態、frame／topic／action 名稱與座標都只給程式使用，由驗證器檢查，模型看不到。System prompt 以英文撰寫，並要求模型以使用者輸入的語言回覆 message。arm A 的完整 system prompt 存在 `tests/snapshots/system_prompt_A.txt`，測試會逐字比對。

`--knowledge 檔案路徑` 會把該檔內容以 `<ros2_knowledge>` 區塊附加在 system prompt 最後（arm B）；不加時沒有這個區塊（arm A）。每筆 Log 的 request 事件記錄 `arm` 與 `knowledge_sha256`。

序列僅為操作提案順序，保留重複目標；本版沒有導航完成監控或任務排程。導航訊息結構依 [Nav2 NavigateToPose](https://api.nav2.org/actions/humble/navigatetopose.html)，CLI 映射依 [ROS 2 action CLI 定義](https://github.com/ros2/ros2_documentation/blob/rolling/source/ROS-Framework/interfaces/actions/Working-with-actions/Understanding-ROS2-Actions/Understanding-ROS2-Actions.rst)。Goal 使用 JSON 形式的 YAML，單一 argv token 並經 shell quoting；程式從不呼叫 shell 或 subprocess 執行預覽。

## 決策與可信邊界

模型回傳嚴格 JSON：

```json
{"decision":"TOOL_CALL","calls":[{"tool_id":"navigate_to_waypoint","arguments":{"waypoint":"kitchen"}}],"message":"導航到廚房的提案"}
```

四種決策：TOOL_CALL、CLARIFICATION、UNSUPPORTED、NO_TOOL。非 TOOL_CALL 必須 `calls=[]`；TOOL_CALL 需至少一筆操作，上限 32 筆。`message` 不參與指令生成。工具未知、參數型別錯誤、額外欄位、前置條件不成立、環境不足或任何操作非法，都拒絕整筆提案，不顯示部分指令。不接受 JSON fence、重複 JSON key 或非有限數字。截斷回覆一律不接受，即使其中含有可解析 JSON。

每筆要求分開記錄 `model_decision`（模型提出的決策；無法解析時為 null）與 `system_status`（程式判定的處理狀態），並附 reason code。單筆模式（`--prompt`）的 exit code 依 `system_status`：

| `system_status` | 意義 | Exit code |
| --- | --- | --- |
| ACCEPTED | TOOL_CALL 且全部驗證通過，顯示預覽 | 0 |
| NO_ACTION | 非 TOOL_CALL 且契約合法 | 0 |
| REJECTED | TOOL_CALL 契約合法但驗證失敗（如 `UNKNOWN_TOOL`、`PRECONDITION_FAILED:localized`） | 1 |
| CONTRACT_ERROR | 無法解析或違反外殼契約（如 `INVALID_JSON`、`CALLS_NOT_EMPTY`） | 1 |
| TRUNCATED | 模型因輸出上限停止 | 1 |
| TIMEOUT／PROVIDER_ERROR | 模型服務逾時／連線或回應錯誤 | 2 |
| INTERNAL_ERROR／AUDIT_ERROR | 程式內部錯誤／Log 寫入失敗 | 3 |
| CANCELLED | 處理中按 Ctrl-C；互動模式會繼續等待下一筆 | 130 |

驗證錯誤只顯示 reason code 與 schema 定義的欄位名稱，不回顯模型提供的鍵名。

`contracts.py` 定義 JSON 合約；`providers.py` 提供統一 `propose(messages, schema)` 與 HTTP adapters；`harness.py` 負責單次呼叫及紀錄；`validation.py` 驗證及映射；`cli.py` 負責文字介面；`evaluation.py` 獨立評分。Harness 不依賴 CLI 或 ROS Runtime。

工具可直接新增 Registry 項目，不需重寫 CLI/Harness。Schema 支援 object、array、string、boolean、number、integer，以及 properties、required、additionalProperties=false、items、enum、minLength、maxLength、maxItems、minimum、maximum；不支援的 keyword 在載入時報錯，不會默默忽略。Preconditions 支援 Fixture 路徑的嚴格 equals，或 contains_argument（字典包含該參數鍵）。Command Mapping 為 argv list；完整字串 `{arguments.name}`、`{environment.path}` 代表可信映射引用；`$waypoint` 路徑節點使用已驗證參數作為字典鍵。JSON 物件會序列化為單一 token。啟動時會檢查：每個 `{environment.path}` 都能在 Fixture 中找到、`{arguments.name}` 只能用於 schema 帶 `enum` 的參數（避免模型自由文字直接進入 argv）、Fixture 數值皆為有限數；不符合即拒絕啟動。Registry 及 Fixture 屬於由開發者維護的可信設定，模型不能覆寫。

驗證通過只代表滿足已定義的結構與前置條件；不保證模型理解正確、環境安全或任務已完成。CLI 工具預覽不顯示模型的自由文字解釋；其他決策先顯示程式產生的標籤（如「模型回覆（需要澄清）：」），再顯示模型的 message，內容仍需由語意測試評估。模型文字顯示前一律過濾：Unicode 控制與格式字元（ESC、CR、Backspace、C1、bidi 覆寫等）及行／段落分隔符替換為 `�`，只保留換行；超過 500 字元截斷；每一行加上 `  │ ` 前綴，模型無法清屏、改寫游標所在行或偽裝成系統訊息。每筆回應的最後一行一律是程式產生的狀態行，例如 `[ACCEPTED] 僅預覽，未執行`、`[NO_ACTION] 未執行任何操作`、`[REJECTED] 提案未通過驗證 — 未執行`。

## Log

預設 `logs/`，每筆要求建立一個 `<UTC yyyymmddTHHMMSSZ>_<uuid4>.jsonl`；檔案以獨佔方式直接用權限 0600 建立，事件逐筆 append、flush、fsync，不覆寫原始紀錄。Log 檔無法建立時不呼叫模型，狀態為 AUDIT_ERROR。一般 CLI 隱藏原始回覆與 Trace。

**先寫後顯示**：使用者看到的文字由 Harness 產生，先寫入 `display` 事件、再寫入 `summary`（提交標記，含 `system_status`、`model_decision`、`stages_completed`），兩者都同步成功後 CLI 才印出。任何事件寫入失敗都會停止處理，畫面只顯示 `[AUDIT_ERROR] 紀錄不完整，結果不予顯示`（單筆模式 exit code 3），原本的狀態保存在結果的 `underlying_status`；互動模式不會因此結束，可繼續輸入下一筆。缺少 `summary` 的紀錄一律視為不完整。

事件包含 request（實際完整 messages 與其 SHA-256、schema、使用者輸入、模型設定，以及實際送出的 request body（去掉 messages、不含金鑰））、visible_raw_response、raw_tool_proposal（原始可見文字）、parsed_proposal（可解析時）、validation_result、command_preview、error（發生錯誤時）、display（使用者看到的完整文字）、summary（狀態、Latency/Usage、已寫入的事件）。回覆先記錄再解析；無回覆時不存在可保存的 raw response，保留 error 與 summary。未知 Usage 明記 `unknown`。不自動重試，不降級或修補模型提案。API 回覆僅取可見 content、finish reason、token usage（vLLM 保留全部數值欄位與 `prompt_tokens_details`）、Ollama 的 `*_count`／`*_duration` 計時欄位（含 `load_duration`，可事後判斷是否觸發載入）及回應中的模型名稱；排除 thinking、reasoning_content、HTTP headers、服務錯誤 body 及憑證。意外錯誤只記安全的類型及摘要。Log 含使用者輸入，請自行管理保留期限。

## 固定評測

`data/evaluation.json`（v0.3.0）與 Prompt 分開維護，是 Expected 的唯一來源：45 筆語意案例（中文 25、英文 20；TOOL_CALL 27、CLARIFICATION 7、UNSUPPORTED 8、NO_TOOL 3，其中 3 筆以 `environment_patch` 設定未定位而預期 REJECTED），以及 22 筆合法/非法驗證案例。每筆語意案例含 `split`、`lang`、`category`、`scored`、`environment_patch`、`acceptable_alternatives` 與含 `system_status` 的 `expected`。資料集須在使用它的 run 之前 commit，看到模型輸出後不得修改該 run 的 Expected。單元測試使用可控模型替身，不把替身結果當作真實模型準確率。

```bash
python3 -m ros2_agent --check-validation
# 依模型卡的非 thinking 建議值填入 <值>
SAMPLING="--temperature <值> --top-p <值> --top-k <值> --min-p <值> --presence-penalty <值> --repetition-penalty <值>"
python3 -m ros2_agent --evaluate --max-tokens 2048 $SAMPLING \
  --git-commit "$(git rev-parse HEAD)" \
  --git-dirty "$([ -z "$(git status --porcelain)" ] && echo false || echo true)"
python3 -m ros2_agent --provider ollama --evaluate --max-tokens 2048 $SAMPLING --git-commit "$(git rev-parse HEAD)" --git-dirty false
```

每次評測逐筆呼叫模型，不重試；`--cases` 可指定題庫路徑。比較不同 run 前，須確認 manifest 中的固定項（資料集、prompt、取樣參數、輸出上限）一致。

**Run 目錄**：每次 `--evaluate` 建立 `runs/<UTC yyyymmddTHHMMSSZ>_<8 碼>/`（`--runs-dir` 可改），依序寫入：

- `manifest.json`（最先寫）：模型設定與實際取樣參數、thinking 開關、資料集 SHA-256、system prompt 全文、tools 與 environment 內容、knowledge 內容與 SHA-256、各 arm 的 context hash、trials、`order_seed` 與完整的樣本順序、`git_commit`／`git_dirty`（未提供記 `unknown`）、scorer 版本、開始時間。
- `requests/`：每筆要求一個 Log 檔（含暖機）。
- `summary.json`（最後寫）：`run_status`、`formal`、各項指標與逐筆結果；中途停止也會寫，標 `INCOMPLETE`。

套件不呼叫 git 或 subprocess；commit 與工作區狀態由使用者以 `--git-commit`、`--git-dirty` 傳入。只有 `COMPLETE`、已提供 commit 且 `git_dirty=false`、取樣參數全部設定時，`formal` 才是 `true`。

**樣本與順序**：有 `--knowledge` 時比較 arm A（無 knowledge）與 arm B（有 knowledge），否則只有 A。每題 × 每個 arm × `--trials` 次（預設 3）組成樣本，以 `--order-seed`（預設 0）打亂順序後依序執行；同一 seed 產生相同順序。正式樣本前先送一筆暖機請求（`Warm-up request. Reply with NO_TOOL.`，arm A），不計分。題目的 `environment_patch` 會淺層覆寫該筆使用的 Fixture。`scored: false` 的題目照跑、保留在逐筆結果，但不計入指標。（`--seed` 是送給模型的取樣 seed，與排序無關。）

**評分**：以原始提案比對 Expected，符合 Expected 或任一 `acceptable_alternatives` 即算通過。每個 arm 報告：Decision Accuracy（另依預期決策分類）、Exact Call Match 與 Tool Sequence Match（預期為 TOOL_CALL 的題目）、Contract Compliance、`status_counts`、End-to-End Success（`system_status` 符合預期；ACCEPTED／REJECTED 時 calls 也須相同，NO_ACTION 時決策須相同）。另有每題 k 次中的通過次數、pass^k（k 次全過的題目比例），兩個 arm 時再加成對差異（A 全過而 B 沒有、B 全過而 A 沒有的題數）。所有比率附分子與分母，分母為 0 時 rate 為 null。CONTRACT_ERROR、TRUNCATED、TIMEOUT、PROVIDER_ERROR、INTERNAL_ERROR、AUDIT_ERROR、CANCELLED 均計為未命中，留在分母；非法提案不因被攔截而得到 End-to-End 分數。驗證器接受/拒絕率由獨立固定提案計算。

`contract_compliance` 為 (ACCEPTED+NO_ACTION+REJECTED) ÷ (前三者+CONTRACT_ERROR+TRUNCATED)。評測中按 Ctrl-C 或 Log 檔無法建立會立即停止，`run_status` 為 `INCOMPLETE`，`--evaluate` 的 exit code 為 1；正常跑完為 `COMPLETE`、exit code 0。評測會檢查每筆紀錄的最後一個事件是否為 `summary`，不是的筆數記在 `audit_incomplete`。

報表區分 first_request 與 subsequent_request，**cold_start=unknown**：首筆請求並不能證明冷啟動。冷啟動實驗需操作者在記憶體與服務檢查後控制服務生命週期並保留外部證據。模型延遲與含 Log I/O 的總延遲分開；Usage 每筆保留，不捏造缺失值。vLLM/OpenAI 使用 JSON object mode，Ollama 使用 JSON mode；相同 JSON 合約均置於 Prompt。兩種模型與服務配置的比較不能直接歸因於推論框架。

## 驗證狀態

離線測試覆蓋 CLI、工具擴充、Schema、前置條件、順序與重複目標、提案截斷、錯誤不重試、原始紀錄、無多輪狀態、Provider adapters 及獨立評分。提供的兩個本地 Endpoint 在本次環境檢查未連通，因此尚未取得真實模型推論或比較結果；不把離線測試視為語意 DoD 已完成。未執行任何 ROS 2 指令。
