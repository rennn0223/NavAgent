# Gate 1 擴充（v0 待審）

依使用者 2026-12-13 的決定與 2026-12-14 過夜指示【6】：第一關契約篩選題組擴充到 ≥ 60 個第一輪 prompt。

**狀態：v0 待審**。由 Claude 起草，題組內容尚待使用者審。結果只作為 v0 的參考。

**組成**：`build_prompts.py` 產生 `prompts_v0.json`，共 75 個 prompt。

- **題目**：15 題。
  - L1 的 5 題：不含 water-cooler-far，它從 v2.1 起不再使用。
  - M3 開發集（L2–L5）的 10 題。
  - 中文 11 題、英文 4 題，沿用題目原本的語言，沒有新寫或翻譯指令。
- **起點**：5 個。
  - c1、c2、c3；
  - 另外兩個取自已檢查過的合法接近點：a1 (1.75, −7.15) 在 Sofa8 旁，a2 (3.1, 4.35) 在 Plant7_463 旁。
- **記憶條件**：oracle v2.1 與相機記憶的 known_labels 完全相同，所以兩種條件的第一輪 prompt 一樣，合併成一個 prompt，兩個條件都列在上面。
- **排除**：正式題組（`experiments/tasks/DRAFT.md` 的 N/K）的指令，由程式檢查。

**凍結**：`PROMPTS.sha256` 在執行前 commit。

**判定**：同 `experiments/v2.1_stage3/screen_contract.py`。

- 每個 prompt 送 5 次，任一 prompt 若出現連續 3 次以上不合契約的回覆，就算一個契約錯誤回合。
- 回合層級的契約錯誤率 = 被標記的 prompt 數 / prompt 數，附 Wilson 95% 信賴區間。
- 門檻 0.05（`docs/MODEL_PREDICTION.md`）。

**待使用者決定**：

- 兩個新增的起點是否可以；
- 要不要補英文或中文版本的同一指令。

## 結果：Qwen4-35B-A3B-FP8（2026-12-14 04:44–04:56，台灣時間；在所有模擬區塊結束後執行）

- prompts SHA-256 `0b109675…6547`，和 `PROMPTS.sha256` 相同。服務模型 375/375 相符。
- 取樣參數：temperature 0.7、top_p 0.8、top_k 20、presence_penalty 1.5；thinking 關閉；JSON 模式。
- 結果檔：`results/screen_gate1_v0.json`。只存合法與否和錯誤類別，不存回覆內容。

| 項目 | 值 |
|---|---|
| prompt / 回覆 | 75 / 375 |
| 不合契約的回覆 | 0 |
| 連續 3 次不合格的 prompt | 0 |
| 回合層級契約錯誤率 | 0/75 = 0.000，Wilson 95% CI [0.000, 0.049] |
| 第一關（門檻 0.05） | 點估計通過；CI 上界 0.049 也在門檻以下 |

- 75 個 prompt 的 CI 上界剛好低於 0.05。要讓 CI 能明確區分門檻附近的模型，需要更多 prompt。
- 題組是 v0 待審。

## Result: m1n + F2 (v1 prompt set, 2026-12-14, Taiwan time; no simulator work running at the same time)

- **Set**: `prompts_m1n_v1.json` = the v0 grid (15 tasks × 5 starts = 75 prompts) with the m1n system prompt for every task. v2.3 uses m1n for all tasks.
  - SHA `289c4023…271d` was committed before the run (680c3df) and matches `PROMPTS_m1n_v1.sha256`.
  - Rebuilding v0 with the changed script gives the original SHA `0b109675…`.
- F2 changes only the find **result**, which a first-turn prompt never sees. The second turn under F2 was covered by the near-choice experiment: 81/81 valid.
- Served model 375/375 matched. Sampling is the same as v0. Results are in `results/screen_gate1_m1n_v1.json`: validity and error class only, no reply text.

| Measure | v0 (m1 / m3 prompts) | **m1n v1** |
|---|---|---|
| Invalid replies | 0 / 375 | **10 / 375** |
| Prompts with ≥ 3 consecutive invalid | 0 | **2** |
| Episode-level contract-error rate | 0/75 = 0.000, CI [0.000, 0.049] | **2/75 = 0.027, Wilson 95% CI [0.007, 0.092]** |
| Gate 1 (threshold 0.05) | pass (point and CI) | **point estimate passes; CI upper bound 0.092 is above the threshold** |

- **All 10 invalid replies are one instruction**, "Go to a sofa next to the red rope barrier." (`l2-sofa-by-barrier`): 5/5 invalid at start c1 and 5/5 at start c3. The same instruction is 5/5 valid at c2, a1 and a2. Error class: `unknown tool 'None'`.
- **Diagnosis**: 6 extra calls; only the JSON key structure was recorded, not the text.
  - At c1 the reply is `{"find": {"label", "near"}, "note"}`: the tool name is used as the key instead of `{"tool": "find", "args": {...}}`.
  - At c2 the same prompt gives the correct form 3/3.
  - So the model means the right call (find with near), but the format breaks the contract. The m1n find line, which is longer than m1's, seems to invite copying `find {...}` literally.
  - Under v0 this instruction used the m3 prompt and was valid.

## Result: Gate 1 v2, m1n 0.3.0 (round 5, 2026-12-14, Taiwan time; no simulator work at the same time)

- **Changes** (user decision round 5, item 1):
  - the m1n find line ends with one standard-format example reply with `near` (cabinet / water cooler, a pair in no Gate 1 or formal instruction); m1n 0.2.0 → 0.3.0;
  - the parser is unchanged.
- **Set** `prompts_m1n_v2.json`: M3 development set (10) + `relations_v2.json` (12 new relation instructions, 7 English / 5 Chinese) × 5 starts = 110 prompts.
  - SHA-256 `0ebe296c…e7f9`, committed before the run (6f18043).
- **Formal-instruction check** (`build_prompts.formal_overlap`, exact match after case/space/punctuation normalisation against `run_v23.sh` M1_ONLY + `tasks_nk.json`):
  - v0 and m1n v1 each contained **25 prompts = the 5 L1 tasks, which are v2.3 formal instructions**;
  - v2 has 0 (the L1 tasks are dropped; the builder refuses to write a set with any).
- Served model 550/550 matched. Same sampling as v0. Results: `results/screen_gate1_m1n_v2.json`.

| Measure | v0 (m1 / m3) | m1n v1 (0.2.0) | **m1n v2 (0.3.0)** |
|---|---|---|---|
| Prompts / replies | 75 / 375 | 75 / 375 | **110 / 550** |
| Invalid replies | 0 | 10 | **0** |
| Prompts flagged (≥ 3 consecutive invalid) | 0 | 2 | **0** |
| Episode-level rate, Wilson 95 % CI | 0.000 [0.000, 0.049] | 0.027 [0.007, 0.092] | **0.000 [0.000, 0.034]** |
| Gate 1 (point estimate ≤ 0.05) | pass | pass (CI upper above 0.05) | **pass** (CI upper below 0.05 too) |

- The instruction flagged in v1 ("Go to a sofa next to the red rope barrier.", development set) is in v2 at all 5 starts: 25/25 valid.
- v1 and v2 differ in both the prompt and the set, so the change in rate cannot be attributed to the example alone.

### v0 and v1 status (user decision round 6, item 2)

**v0 and m1n v1: 含正式指令，僅供參考** (each held the 5 L1 tasks, which are v2.3 formal instructions; 25 prompts each).
Only the v2 results below count.

## Result: Gate 1 v2, m1 prompt beside m1n 0.3.0 (round 6, 2026-12-14, Taiwan time; no simulator work at the same time)

- **Set** `prompts_m1_v2.json`: the same 110 prompts as `prompts_m1n_v2.json` (same ids, user messages, memories),
  with the m1 system prompt (`navagent.agent.SYSTEM`, toolset 0.1.0; its find line has no `near` argument).
  SHA-256 `d37125af…4270`, committed before the run (a6c51af). Served model 550/550 matched; same sampling.
  Results: `results/screen_gate1_m1_v2.json`.

| Measure (v2 set, 110 prompts × 5) | m1 (0.1.0) | m1n (0.3.0) |
|---|---|---|
| Invalid replies | 44 / 550 | 0 / 550 |
| Prompts flagged (≥ 3 consecutive invalid) | 9 | 0 |
| Episode-level rate, Wilson 95 % CI | **0.082 [0.044, 0.148]** | 0.000 [0.000, 0.034] |
| Gate 1 (point estimate ≤ 0.05) | **fail** | pass |

- m1 errors: `unknown tool 'None'` 29, `find needs a non-empty string args.label` 15 (error strings from the parser only;
  reply text not stored).
- Flagged m1 prompts: 8 of the 9 are relation instructions from `relations_v2.json` (r2-*), 1 is the development-set
  `l2-sofa-by-barrier` (2 starts). Inference, not tested: the m1 prompt gives no way to express "next to X", and on
  these instructions the model often returns a reply without a tool.
- This set is not the set m1 was screened on in v0 (L1 tasks, m1 pass 0/25 flagged there); the m1 formal tasks (L1)
  are excluded from v2 by design, so this result says how m1 handles relation instructions, not the L1 tasks.

**Scope (user decision round 7, item 2):** v2.3 uses m1n in all three groups; the m1 Gate 1 result applies to
non-relation instructions only.

## Result: Gate 1 v2, m1n 0.3.0, Qwen3.5-4B (round 14, 2026-12-16 04:03–04:16 UTC; no simulator or Nav2 work at the same time)

- User decision 2026-12-16 round 14, item 2: second vLLM container beside qwen4-vllm (which was not touched), bound to
  127.0.0.1:8002 only, `experiments/v2.4/takeover/serve_4b.sh`:
  - image `sha256:94aeafe6…` (repo digest `vllm/vllm-openai@sha256:61491ab1…`, vLLM 0.35.0rc1.dev807+gb94097132);
  - `Qwen/Qwen3.5-4B`, HF revision `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a`;
  - `--quantization fp8 --reasoning-parser qwen3`, KV 3 GiB nvfp4, max-model-len 8192, max-num-seqs 2.
  - Weights 5.03 GiB after load. 5 warm-up requests, discarded.
- Same set (`prompts_m1n_v2.json`, SHA-256 `0ebe296c…`), sampling and rule as the 35B run. Served model 550/550
  matched. Results: `results/screen_gate1_m1n_v2_qwen35-4b.json` (validity, error class, timing; no reply text).

| Measure (v2 set, 110 prompts × 5) | Qwen4-35B-A3B (round 5) | **Qwen3.5-4B** |
|---|---|---|
| Invalid replies | 0 / 550 | **13 / 550** |
| Prompts flagged (≥ 3 consecutive invalid) | 0 | **0** |
| Episode-level rate, Wilson 95 % CI | 0.000 [0.000, 0.034] | **0.000 [0.000, 0.034]** |
| Gate 1 (point estimate ≤ 0.05) | pass | **pass** |

- All 13 invalid replies are the same error: `go_to needs a non-empty string args.id` (a first-turn go_to without an
  id; parser error string only).
- They are on development-set prompts:
  - `l4-plant-then-reception` (6, at 5 starts) and `l4-reception-then-sofa` (4) are multi-step instructions;
  - `l3-visitor|a2` had 3 invalid, not consecutive.
- None on the relation set (r2-*).
- Timing per reply (sequential, simulator and the 35B service idle but loaded):
  - latency median 1.49 s (p10 1.18, p90 1.63, max 2.26);
  - TTFT median 0.127 s;
  - completion tokens median 36;
  - decode median 25.6 tok/s.
- B-3a measured 40.7 tok/s with the simulator and the 35B service stopped. The slower decode here is inferred to come
  from sharing memory bandwidth (not measured separately).
- Memory: available 34.2 GB before the start; lowest 18.0 GB during load and the run (sampled every 2 s).
