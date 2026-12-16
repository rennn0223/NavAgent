# Round 14 (2026-12-16): Qwen3.5-4B Gate 1 and decision-consistency pilot

User decision 2026-12-16 round 14, items 2 and 3. **Offline, exploratory, no threshold.** No simulator or Nav2 work
ran during either step; the 35B service was not restarted or changed.

## Gate 1
See `experiments/gate1/README.md` (round 14 section). In short: 0/110 prompts flagged, Wilson 95 % CI [0, 0.034],
pass. 13/550 invalid replies, all "go_to needs a non-empty string args.id", 10 of them on the two multi-step
development prompts.

## Decision-consistency pilot

**Requests** (`experiments/v2.1_stage2/build_replay.py --all`):
- Every decision point of the v2.3 formal round: 324 episodes, 1393 requests.
  - By the 35B's logged tool: find 324, go_to 324, wait 422, done 323.
  - There were no contract errors in v2.3.
- The rebuilt prompt-token count (35B tokenizer) equals the logged count for 1322/1393; the other 71 differ by ±1
  token. They start at turn 1 of 16 episodes, so the first observation is involved (推論: rounding of the logged pose).

**Procedure** (`experiments/v2.4/takeover/consistency.py`):
- Each request was sent once to 4B (127.0.0.1:8002), then once more to the 35B (127.0.0.1:8001), sequentially.
- Agent sampling: temperature 0.7, top_p 0.8, top_k 20, presence 1.5, thinking off, JSON mode.
- Only the parsed tool and args are kept.
- Each model's decision is compared with the call the 35B made in the formal round.
- "Same target": find = (label, near), go_to / done = id.

Results: `consistency_v23_4b.json`.

| Step (35B's logged tool) | Category | n | 4B valid | 4B same tool | **4B same tool + target** | 35B repeat same tool + target (upper bound) |
|---|---|---|---|---|---|---|
| all | all | 1393 | 0.996 | 0.977 | **0.950** | 1.000 |
| find | main (4 tasks) | 144 | 1.000 | 0.965 | **0.965** | 1.000 |
| find | N (N1, N3, N4) | 108 | 1.000 | 1.000 | **0.722** | 1.000 |
| find | K (K1) | 36 | 1.000 | 1.000 | **0.806** | 1.000 |
| find | info-desk | 36 | 0.833 | 0.250 | **0.222** | 1.000 |
| go_to | every category | 324 | 1.000 | 1.000 | **1.000** | 1.000 |
| wait | every category | 422 | 1.000 | 1.000 | **1.000** | 1.000 |
| done | every category | 323 | 1.000 | 1.000 | **1.000** | 1.000 |

**All 70 disagreements are on the first turn (find).** Two patterns:

- **Relation dropped (N, K): 35 of 144 first finds.**
  - 4B calls `find` without `near` (N3 10/36, N4 11/36, K1 7/36, N1 7/36).
  - 2 more N1 replies use `near: "coffee table"`, which is not a known label, where the 35B uses `"table"`.
- **find skipped (info-desk 27/36, sofa-from-c2 5/36): 4B goes straight to `go_to` with an id it made up.**
  - The ids were "information desk", "1", "12345", "<sofa_id>", or no id (6 invalid).
  - One info-desk reply has `near: ""` (counted as a different target).

Three examples (tool and args only):

| Task | Turn | 35B (formal round) | 4B |
|---|---|---|---|
| info-desk | 1 | find {label: information desk} | go_to {id: "information desk"} |
| N3 | 1 | find {label: sofa, near: table} | find {label: sofa} |
| K1 | 1 | find {label: plant, near: barrier} | find {label: plant} |

go_to, wait, done: no disagreements, so no examples.

**Reading (推論)**:
- After the first turn, every request carries the 35B's own earlier steps (its find result, its go_to), so the next step
  is nearly determined. The 100 % agreement on go_to / wait / done says 4B follows an established plan. It does not say
  4B would make the same plan.
- The first decision is where the models differ. That is also where a takeover right after the instruction would
  happen.
- The 35B repeated its own logged decision at every point (1393/1393) at temperature 0.7, so sampling variance is not
  what separates the two models here.
- Cost of each pattern (not run):
  - A made-up id makes the agent return UNKNOWN_ID, costing one turn.
  - A dropped relation leads to the nearest plant or sofa, which on N/K is not an answer object; that is a likely
    failure or a 謊報.

**Latency** (median per request, sequential): 4B 1.32 s, 35B 1.88 s (the simulator and Nav2 idle but running).

## Container and memory
- The 4B container `navagent-4b` was started 03:59:44 UTC, stopped and deleted 04:47 UTC.
  - Image `sha256:94aeafe6…` (`vllm/vllm-openai@sha256:61491ab1…`), HF revision `851bf6e8…`.
  - Arguments in `serve_4b.sh`.
- Available memory:

  | Point | Available |
  |---|---|
  | Before the start | 34.2 GB (MemAvailable 35.0 GB) |
  | With 4B loaded, steady | ~21.4 GB |
  | Lowest, during load at 04:02 | 18.0 GB |
  | After deletion | 34.5 GB |

- 35B after the work: `/health` 200, container started 2026-12-13 with 0 restarts. The 5-prompt spot check was 5/5
  valid, latency 1.75–2.21 s (before: 5/5, 1.75–2.13 s).
