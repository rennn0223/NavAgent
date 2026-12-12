### 20261212T180114Z_3d70ad97 (18 episodes, 87 LLM calls; 72% of LLM call time was spent standing still)

| latency source | call s: find / go_to / wait / done | stopped share of episode | waiting-for-LLM share | episode s (median, wall) |
|---|---|---|---|---|
| as run (Qwen4, simulator on) | 1.711 / 2.022 / 1.557 / 2.073 | 0.341 | 0.216 | 32.8 |
| q35_4b_pc_on (B-3a, simulator off) | 0.711 / 0.967 / 0.755 / 0.86 | 0.241 | 0.108 | 27.2 |
| qwen4_pc_on (B-3a, simulator off) | 1.113 / 1.407 / 0.993 / 1.324 | 0.279 | 0.151 | 28.8 |
| q35_27b_pc_on (B-3a, simulator off) | 3.716 / 4.872 / 3.716 / 4.72 | 0.454 | 0.384 | 41.4 |

### 20261212T181443Z_f75bff51 (18 episodes, 100 LLM calls; 83% of LLM call time was spent standing still)

| latency source | call s: find / go_to / wait / done | stopped share of episode | waiting-for-LLM share | episode s (median, wall) |
|---|---|---|---|---|
| as run (Qwen4, simulator on) | 1.597 / 1.856 / 1.507 / 1.787 | 0.394 | 0.23 | 29.5 |
| q35_4b_pc_on (B-3a, simulator off) | 0.711 / 0.967 / 0.755 / 0.86 | 0.311 | 0.12 | 26.0 |
| qwen4_pc_on (B-3a, simulator off) | 1.113 / 1.407 / 0.993 / 1.324 | 0.35 | 0.168 | 27.6 |
| q35_27b_pc_on (B-3a, simulator off) | 3.716 / 4.872 / 3.716 / 4.72 | 0.559 | 0.415 | 41.1 |

