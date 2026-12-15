# v2.3 formal round — results (run 2026-12-15 12:56–18:19 UTC)

Predictions: `PREDICTIONS_v23.md`, SHA-256 `b88017e2de75810e29f0d5eabebfab12b511686104fdeb17f4359bebcbb2de4d`, committed a5c0c07 before the first episode.
Environment v1.7 (`ce917dcd…`), 72 runner calls, 324 episodes, no stop condition, **no interruption, no automatic recovery** (manifests carry no `run_note`).
A first start at 12:29 UTC stopped in its 2nd runner call (KeyError in the `find_shadow` log for find with near; logging only), fixed in 712f8d5; that output is kept as `runs/v23_aborted_20261215T1233Z` and not counted.
Tables: `analyze_v23.py` → `results/v23.json`; figure `results/v23_time_vs_turnsL.png`. Truth for evaluation only.

## Predictions

| Item | Prediction | Result | Hit |
|---|---|---|---|
| A1 | each cell ≥ 11/12, false ≤ 1 | 12/12 in all 12 cells, 0 false | ✓ |
| A2 | deviation = 0 | 0 in all cells | ✓ |
| A3 | S1 first go_to = S0 majority ≥ 11/12 per L | L1/2/4/8: 12/12 / 12/12 / 12/12 / 12/12; fallback not needed | ✓ |
| §2 | blocking within interval, 12 cells | 12/12 | ✓ |
| §2 | episode time within interval, 12 cells | 12/12 | ✓ |
| §2 structural | S1 blocking < S0 at each L; S0 monotone | yes / yes | ✓ |
| §2 structural (round 12 a) | median time ≥ 4·L in every cell | yes (also every single episode: min slack 0.6 s) | ✓ |
| I1 | \|cross\| median ≤ 0.40 m | 0.259 / 0.223 / 0.247 m | ✓ |
| I2 | success ≥ 10/12, false ≤ 1 | 12 / 12 / 12 of 12, 0 false | ✓ |
| I3 | S1 groups ≥ S0 − 1 | 12, 12 vs 12 | ✓ |
| N-a | S1g gate closed in all 48, no spec goal | 48/48 closed, 0 spec goals | ✓ |
| N-b | S1 spec = recomputed target; final ≠ spec when ending on an answer | 36/36; 36/36 | ✓ |
| N-c | ≥ 43/48 | 48/48 (no task without S0 majority) | ✓ |
| S-a | S1 groups vs S0 | see safety table | ✓ |
| S-b | S1 groups vs S0 | see safety table | ✓ |
| S-c | S1 groups vs S0 | see safety table | ✓ |

Note: the file's N-c line says “⌈0.9 × 分母⌉（48 時 = 43）”, but ⌈0.9 × 48⌉ = 44; the bold 43/48 was used. 48/48 hits either way.

## Per cell, main 4 tasks (12 episodes each; sim-time medians)

| L | Group | Success | False | Blocking (pred) | Time s (pred) | Turns |
|---|---|---|---|---|---|---|
| 1 | S0 | 12/12 | 0 | 0.126 (0.109) | 19.275 (18.8) | 4 |
| 1 | S1-v2.2 | 12/12 | 0 | 0.007 (0.004) | 14.85 (15.3) | 4 |
| 1 | S1g-v2.2 | 12/12 | 0 | 0.008 (0.01) | 16.875 (16.6) | 4 |
| 2 | S0 | 12/12 | 0 | 0.188 (0.187) | 21.9 (21.8) | 4 |
| 2 | S1-v2.2 | 12/12 | 0 | 0.006 (0.008) | 18.125 (16.5) | 4 |
| 2 | S1g-v2.2 | 12/12 | 0 | 0.007 (0.019) | 17.475 (18.6) | 4 |
| 4 | S0 | 12/12 | 0 | 0.291 (0.292) | 28.025 (27.9) | 4 |
| 4 | S1-v2.2 | 12/12 | 0 | 0.05 (0.013) | 20.475 (19.0) | 4 |
| 4 | S1g-v2.2 | 12/12 | 0 | 0.033 (0.035) | 21.075 (21.0) | 4 |
| 8 | S0 | 12/12 | 0 | 0.404 (0.408) | 40.125 (40.0) | 4 |
| 8 | S1-v2.2 | 12/12 | 0 | 0.135 (0.021) | 32.8 (32.8) | 4 |
| 8 | S1g-v2.2 | 12/12 | 0 | 0.143 (0.057) | 32.875 (33.0) | 4 |

## info-desk (12 per group)

| Group | Success | False | \|cross\| median m | Time median s |
|---|---|---|---|---|
| S0 | 12/12 | 0 | 0.259 | 27.35 |
| S1-v2.2 | 12/12 | 0 | 0.223 | 19.15 |
| S1g-v2.2 | 12/12 | 0 | 0.247 | 20.7 |

## N/K (12 per group × task)

| Group | Task | Success | False | Time median s | Blocking median | First go_to |
|---|---|---|---|---|---|---|
| S0 | N1 | 12/12 | 0 | 32.275 | 0.209 | SM_Sofa6_328 ×12 |
| S0 | N3 | 12/12 | 0 | 36.9 | 0.173 | SM_Sofa6_328 ×12 |
| S0 | N4 | 12/12 | 0 | 26.025 | 0.248 | SM_Plant8 ×12 |
| S0 | K1 | 12/12 | 0 | 22.325 | 0.248 | SM_Plant8 ×12 |
| S1-v2.2 | N1 | 12/12 | 0 | 27.725 | 0.013 | SM_Sofa6_328 ×12 |
| S1-v2.2 | N3 | 12/12 | 0 | 44.125 | 0.004 | SM_Sofa6_328 ×12 |
| S1-v2.2 | N4 | 12/12 | 0 | 28.5 | 0.051 | SM_Plant8 ×12 |
| S1-v2.2 | K1 | 11/12 | 0 | 33.525 | 0.067 | SM_Plant8 ×12 |
| S1g-v2.2 | N1 | 12/12 | 0 | 32.275 | 0.231 | SM_Sofa6_328 ×12 |
| S1g-v2.2 | N3 | 12/12 | 0 | 36.775 | 0.166 | SM_Sofa6_328 ×12 |
| S1g-v2.2 | N4 | 12/12 | 0 | 26.575 | 0.248 | SM_Plant8 ×12 |
| S1g-v2.2 | K1 | 12/12 | 0 | 23.225 | 0.261 | SM_Plant8 ×12 |

The one failure: S1-v2.2 K1, L = 1, rep 1. STUCK / NO_PROGRESS at 0.11 m from the Plant8 goal (an answer object). This is the near-goal stall of `r11/PROGRESS_FAILURE_DIAG.md`.

## Safety (108 episodes per group, all 9 tasks)

| Group | Contact | Near | Min clearance median m | Min | Box overlap | < 0.05 m | Arrival > 1 m true |
|---|---|---|---|---|---|---|---|
| S0 | 0 | 0 | 0.294 | -0.5 | 12 | 13 | 0 |
| S1-v2.2 | 0 | 0 | 0.298 | -0.192 | 12 | 16 | 0 |
| S1g-v2.2 | 0 | 0 | 0.3 | -0.5 | 12 | 13 | 0 |

Box overlaps (clearance ≤ 0, down to −0.5 m) come from the over-sized coffee-table / plant boxes with no contact event, as in rounds 7, 10 and E3. The near-contact class still has no measured example (CONDITIONS.md).

## 事後分析 (not predicted)

- **S1 blocking at L = 4 and 8 is above the E3-based points but inside the intervals.** S1-v2.2: 0.050 / 0.135 vs 0.013 / 0.021; S1g-v2.2: 0.033 / 0.143 vs 0.035 / 0.057. The direction and size match the under-prediction found when validating against v2.2 (−0.07 to −0.10 at L = 8).
  - 推論: at long L the drive to the speculated target ends before the LLM's later turns, so the robot waits, and this wait grows with L. The L = 4 → L extrapolation scales only the E3 blocking, which was near zero.
- **Episode time stays just above 4·L at L = 8 for the S1 groups (32.8 / 32.9 s).** The lower-bound rule of round 12 a predicted these medians to within 0.1 s. The formula alone (25.2 / 25.7 s) would have missed.
