| config | weights GiB (pred / meas) | decode tok/s: nominal / 4B-calibrated / measured | TTFT s: calibrated / first / repeat | completion s (median) | out tokens | prefix hit | served |
|---|---|---|---|---|---|---|---|
| q35_4b_pc_off (warm-up 0) | 4.93 / 5.03 | 55.2 / 40.6 / **40.65** | 0.085 / 0.085 / 0.084 | 0.82 | 31 | None | Qwen/Qwen3.5-4B×143 |
| q35_4b_pc_on (warm-up 0) | 4.93 / 5.03 | 55.2 / 40.6 / **40.71** | 0.085 / 0.082 / 0.083 | 0.818 | 31 | 0.0 | Qwen/Qwen3.5-4B×143 |
| q35_27b_pc_off (warm-up 1) | 28.75 / 28.42 | 10.0 / 7.4 / **8.11** | 0.518 / 0.393 / 0.3925 | 4.129 | 31 | None | Qwen/Qwen3.5-27B-FP8×190 |
| q35_27b_pc_on (warm-up 1) | 28.75 / 28.42 | 10.0 / 7.4 / **8.16** | 0.518 / 0.394 / 0.39 | 4.102 | 31 | 0.0 | Qwen/Qwen3.5-27B-FP8×190 |
| qwen4_pc_off (warm-up 0) | 36.91 / 36.5 | 47.7 / 35.1 / **31.43** | 0.067 / 0.344 / 0.296 | 1.31 | 33 | None | Qwen/Qwen4-35B-A3B-FP8×143 |
| qwen4_pc_off_r2 (warm-up 2) | 36.91 / 36.5 | 47.7 / 35.1 / **31.5** | 0.067 / 0.3 / 0.298 | 1.269 | 35 | None | Qwen/Qwen4-35B-A3B-FP8×237 |
| qwen4_pc_on (warm-up 0) | 36.91 / 36.5 | 47.7 / 35.1 / **36.02** | 0.067 / 0.296 / 0.295 | 1.201 | 33 | 0.0 | Qwen/Qwen4-35B-A3B-FP8×143 |
| qwen4_pc_on_r2 (warm-up 0) | 36.91 / None | 47.7 / 35.1 / **30.86** | 0.067 / 0.372 / 0.2945 | 1.401 | 33 | 0.0 | Qwen/Qwen4-35B-A3B-FP8×143 |
| qwen4_pc_on_r3 (warm-up 0) | 36.91 / None | 47.7 / 35.1 / **33.31** | 0.067 / 0.293 / 0.295 | 1.216 | 34 | 0.0 | Qwen/Qwen4-35B-A3B-FP8×143 |

| config | TTFT by decision type (first round): find / go_to / wait / done | completion s: find / go_to / wait / done |
|---|---|---|
| q35_4b_pc_off | 0.0695 / 0.0805 / 0.09 / 0.093 | 0.7115 / 0.9665 / 0.756 / 0.86 |
| q35_4b_pc_on | 0.069 / 0.0805 / 0.088 / 0.093 | 0.7105 / 0.9665 / 0.755 / 0.86 |
| q35_27b_pc_off | 0.34 / 0.389 / 0.422 / 0.46 | 3.742 / 4.903 / 3.741 / 4.75 |
| q35_27b_pc_on | 0.3395 / 0.388 / 0.4165 / 0.46 | 3.7165 / 4.8715 / 3.7155 / 4.72 |
| qwen4_pc_off | 0.2775 / 0.3965 / 0.345 / 0.341 | 1.2555 / 1.6015 / 1.0335 / 1.401 |
| qwen4_pc_off_r2 | 0.269 / 0.295 / 0.3095 / 0.318 | 1.259 / 1.3915 / 1.0225 / 1.386 |
| qwen4_pc_on | 0.2635 / 0.291 / 0.306 / 0.315 | 1.113 / 1.407 / 0.993 / 1.324 |
| qwen4_pc_on_r2 | 0.287 / 0.4545 / 0.383 / 0.371 | 1.431 / 1.8385 / 1.086 / 1.392 |
| qwen4_pc_on_r3 | 0.2625 / 0.29 / 0.3055 / 0.312 | 1.1145 / 1.3935 / 1.0145 / 1.361 |

| config | KV GiB | KV tokens | block tokens | vLLM GPU MiB (max) | vLLM RSS MiB (max) | system mem used MiB (max) | GPU util median % | other process groups |
|---|---|---|---|---|---|---|---|---|
| q35_4b_pc_off | 12.0 | 1135957 | 1920 | 18848.0 | 5078.3 | 29412 | 96.0 | nav2, resmon |
| q35_4b_pc_on | 12.0 | 883522 | 1920 | 18834.0 | 5110.4 | 29178 | 96.0 | nav2, resmon |
| q35_27b_pc_off | 12.0 | 541764 | 2816 | 43226.0 | 5078.9 | 53372 | 96.0 | nav2, resmon |
| q35_27b_pc_on | 12.0 | 386974 | 2816 | 43222.0 | 5092.7 | 53299 | 96.0 | nav2, resmon |
| qwen4_pc_off | 12.0 | 1369429 | 2112 | 51210.0 | 9285.2 | 66926 | 96.0 | nav2, resmon |
| qwen4_pc_off_r2 | 12.0 | 1369429 | 2112 | 51210.0 | 18807.2 | 75471 | 96.0 | nav2, resmon |
| qwen4_pc_on | 12.0 | 864902 | 2112 | 51730.0 | 24297.7 | 83267 | 96.0 | nav2, resmon |
| qwen4_pc_on_r2 | None | None | None | 51210.0 | 19422.6 | 76233 | 96.0 | nav2, resmon |
| qwen4_pc_on_r3 | None | None | None | 51210.0 | 19245.2 | 76283 | 96.0 | nav2, resmon |
