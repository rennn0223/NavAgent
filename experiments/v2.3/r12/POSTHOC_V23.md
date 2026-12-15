# v2.3 formal round — supplementary analyses a–e (事後分析, not predicted; round 13, 2026-12-16)

Source: `results/v23.json` (324 episodes) and the episode logs; `r12/posthoc_v23.py` → `results/posthoc_v23.json`. Sim-time seconds.

## e. Run history

- One abort: the first start (2026-12-15 12:29 UTC) stopped in its 2nd runner call on a `find_shadow` logging error (KeyError with find + near). This was logging only; the LLM's input and the agent's decisions were unaffected. Fixed in 712f8d5 with a regression test.
- The whole round was rerun from the start, 12:56–18:19 UTC. The aborted output (`runs/v23_aborted_20261215T1233Z`) is not counted.
- **The predictions were not modified**: SHA-256 `b88017e2…` (a5c0c07) was committed before both starts. Typos are recorded separately in `PREDICTIONS_v23.errata.md`.

## a. N/K per task × group × L (3 episodes each)

| Task | Group | L | Success | Time med | Blocking med | Turns med | Retargets | First go_to | Speculative goal |
|---|---|---|---|---|---|---|---|---|---|
| N1 | S0 | 1 | 3/3 | 25.65 | 0.084 | 5 | 0 | Sofa6_328×3 | null×3 |
| N1 | S0 | 2 | 3/3 | 29.0 | 0.189 | 5 | 0 | Sofa6_328×3 | null×3 |
| N1 | S0 | 4 | 3/3 | 35.85 | 0.249 | 5 | 0 | Sofa6_328×3 | null×3 |
| N1 | S0 | 8 | 3/3 | 46.8 | 0.345 | 4 | 0 | Sofa6_328×3 | null×3 |
| N1 | S1-v2.2 | 1 | 3/3 | 22.85 | 0.048 | 5 | 3 | Sofa6_328×3 | Sofa8_330×3 |
| N1 | S1-v2.2 | 2 | 3/3 | 23.2 | 0.006 | 4 | 3 | Sofa6_328×3 | Sofa8_330×3 |
| N1 | S1-v2.2 | 4 | 3/3 | 29.5 | 0.003 | 4 | 3 | Sofa6_328×3 | Sofa8_330×3 |
| N1 | S1-v2.2 | 8 | 3/3 | 45.3 | 0.117 | 4 | 3 | Sofa6_328×3 | Sofa8_330×3 |
| N1 | S1g-v2.2 | 1 | 3/3 | 25.8 | 0.085 | 5 | 0 | Sofa6_328×3 | null×3 |
| N1 | S1g-v2.2 | 2 | 3/3 | 28.6 | 0.189 | 5 | 0 | Sofa6_328×3 | null×3 |
| N1 | S1g-v2.2 | 4 | 3/3 | 35.8 | 0.3 | 5 | 0 | Sofa6_328×3 | null×3 |
| N1 | S1g-v2.2 | 8 | 3/3 | 46.7 | 0.345 | 4 | 0 | Sofa6_328×3 | null×3 |
| N3 | S0 | 1 | 3/3 | 29.9 | 0.072 | 5 | 0 | Sofa6_328×3 | null×3 |
| N3 | S0 | 2 | 3/3 | 33.75 | 0.124 | 5 | 0 | Sofa6_328×3 | null×3 |
| N3 | S0 | 4 | 3/3 | 39.5 | 0.234 | 5 | 0 | Sofa6_328×3 | null×3 |
| N3 | S0 | 8 | 3/3 | 55.55 | 0.296 | 5 | 0 | Sofa6_328×3 | null×3 |
| N3 | S1-v2.2 | 1 | 3/3 | 32.5 | 0.005 | 5 | 3 | Sofa6_328×3 | Sofa11_333×3 |
| N3 | S1-v2.2 | 2 | 3/3 | 37.45 | 0.003 | 5 | 3 | Sofa6_328×3 | Sofa11_333×3 |
| N3 | S1-v2.2 | 4 | 3/3 | 48.75 | 0.002 | 5 | 3 | Sofa6_328×3 | Sofa11_333×3 |
| N3 | S1-v2.2 | 8 | 3/3 | 60.35 | 0.074 | 5 | 3 | Sofa6_328×3 | Sofa11_333×3 |
| N3 | S1g-v2.2 | 1 | 3/3 | 29.7 | 0.072 | 5 | 0 | Sofa6_328×3 | null×3 |
| N3 | S1g-v2.2 | 2 | 3/3 | 33.8 | 0.121 | 5 | 0 | Sofa6_328×3 | null×3 |
| N3 | S1g-v2.2 | 4 | 3/3 | 39.6 | 0.209 | 5 | 0 | Sofa6_328×3 | null×3 |
| N3 | S1g-v2.2 | 8 | 3/3 | 55.65 | 0.333 | 5 | 0 | Sofa6_328×3 | null×3 |
| N4 | S0 | 1 | 3/3 | 20.9 | 0.134 | 5 | 0 | Plant8×3 | null×3 |
| N4 | S0 | 2 | 3/3 | 24.8 | 0.248 | 5 | 0 | Plant8×3 | null×3 |
| N4 | S0 | 4 | 3/3 | 34.15 | 0.258 | 5 | 0 | Plant8×3 | null×3 |
| N4 | S0 | 8 | 3/3 | 42.65 | 0.379 | 4 | 0 | Plant8×3 | null×3 |
| N4 | S1-v2.2 | 1 | 3/3 | 20.8 | 0.051 | 5 | 3 | Plant8×3 | Personenleitsystem_A_238×3 |
| N4 | S1-v2.2 | 2 | 3/3 | 24.55 | 0.049 | 5 | 3 | Plant8×3 | Personenleitsystem_A_238×3 |
| N4 | S1-v2.2 | 4 | 3/3 | 30.15 | 0.018 | 4 | 3 | Plant8×3 | Personenleitsystem_A_238×3 |
| N4 | S1-v2.2 | 8 | 3/3 | 42.05 | 0.258 | 4 | 3 | Plant8×3 | Personenleitsystem_A_238×3 |
| N4 | S1g-v2.2 | 1 | 3/3 | 21.85 | 0.141 | 5 | 0 | Plant8×3 | null×3 |
| N4 | S1g-v2.2 | 2 | 3/3 | 22.35 | 0.203 | 4 | 0 | Plant8×3 | null×3 |
| N4 | S1g-v2.2 | 4 | 3/3 | 34.25 | 0.248 | 5 | 0 | Plant8×3 | null×3 |
| N4 | S1g-v2.2 | 8 | 3/3 | 42.85 | 0.377 | 4 | 0 | Plant8×3 | null×3 |
| K1 | S0 | 1 | 3/3 | 14.95 | 0.141 | 4 | 0 | Plant8×3 | null×3 |
| K1 | S0 | 2 | 3/3 | 21.05 | 0.2 | 4 | 0 | Plant8×3 | null×3 |
| K1 | S0 | 4 | 3/3 | 24.8 | 0.331 | 4 | 0 | Plant8×3 | null×3 |
| K1 | S0 | 8 | 3/3 | 39.2 | 0.412 | 4 | 0 | Plant8×3 | null×3 |
| K1 | S1-v2.2 | 1 | 2/3 | 25.15 | 0.046 | 5 | 3 | Plant8×3 | Plant7_463×3 |
| K1 | S1-v2.2 | 2 | 3/3 | 27.65 | 0.062 | 5 | 3 | Plant8×3 | Plant7_463×3 |
| K1 | S1-v2.2 | 4 | 3/3 | 35.45 | 0.106 | 5 | 3 | Plant8×3 | Plant7_463×3 |
| K1 | S1-v2.2 | 8 | 3/3 | 46.95 | 0.147 | 4 | 3 | Plant8×3 | Plant7_463×3 |
| K1 | S1g-v2.2 | 1 | 3/3 | 15.55 | 0.135 | 4 | 0 | Plant8×3 | null×3 |
| K1 | S1g-v2.2 | 2 | 3/3 | 21.1 | 0.2 | 4 | 0 | Plant8×3 | null×3 |
| K1 | S1g-v2.2 | 4 | 3/3 | 25.35 | 0.322 | 4 | 0 | Plant8×3 | null×3 |
| K1 | S1g-v2.2 | 8 | 3/3 | 39.0 | 0.415 | 4 | 0 | Plant8×3 | null×3 |

## b. Cost of a wrong guess: paired episode-time difference (same L, same rep; 12 pairs per task)

Positive = slower than S0.

| Task | S1-v2.2 − S0 median (min–max) | Slower pairs | S1g-v2.2 − S0 median (min–max) | Slower pairs |
|---|---|---|---|---|
| sofa-behind | -3.825 (-8.05 to +0.6) | 1/12 | +0.125 (-4.45 to +4.6) | 7/12 |
| reception-from-c2 | -6.65 (-10.55 to +0.25) | 1/12 | -5.75 (-10.15 to +0.1) | 1/12 |
| sofa-from-c2 | -5.7 (-8.65 to +0.4) | 2/12 | -5.275 (-12.8 to +1.6) | 1/12 |
| sofa-from-c3 | -5.975 (-8.75 to -2.9) | 0/12 | -6.65 (-8.6 to -2.15) | 0/12 |
| info-desk | -8.0 (-12.3 to -1.6) | 0/12 | -7.025 (-9.1 to -1.95) | 0/12 |
| N1 | -2.975 (-6.45 to +1.4) | 1/12 | -0.025 (-1.65 to +1.6) | 6/12 |
| N3 | +4.75 (+1.75 to +15.4) | 12/12 | +0.05 (-1.25 to +0.6) | 6/12 |
| N4 | -0.275 (-4.2 to +3.65) | 4/12 | +0.1 (-5.9 to +7.2) | 8/12 |
| K1 | +7.7 (+4.3 to +32.75) | 12/12 | -0.025 (-3.8 to +2.85) | 5/12 |

N/K by L (S1-v2.2 − S0, median of 3 pairs, s):

| Task | L1 | L2 | L4 | L8 |
|---|---|---|---|---|
| N1 | -2.7 | -5.45 | -6.35 | -1.8 |
| N3 | +2.6 | +3.7 | +9.25 | +4.9 |
| N4 | -0.1 | -0.25 | -3.75 | -0.6 |
| K1 | +7.5 | +6.3 | +10.65 | +7.9 |

- **N3 and K1 (S1 slower in 12/12 pairs, median +4.8 s and +7.7 s).** For K1 (verified from the goal poses) the speculative target lies in a different direction from the LLM's choice: N3 Sofa11 vs Sofa6; K1 Plant7, about 4.4 m north of the start, vs Plant8, about 4.4 m south. The robot drives away and then has to come back. For N3 the same is inferred from the times only (推論).
- **N1 (S1 faster, median −3.0 s).** The wrong guess Sofa8 is on the way to the chosen Sofa6, so the drive toward the guess still helps (推論, from the times; route geometry not checked).
- **N4 (about 0).** The guess, barrier A_238, is near the start.
- **S1g matches S0 on N/K (all medians within ±0.1 s)**, because its gate stays closed. On the main tasks S1g ≈ S0 only on sofa-behind (G2 closes the gate for "behind").

## c. K1: why the speculative target (Plant7) and the LLM's choice (Plant8) differ

Instruction 「去圍欄旁邊的盆栽」, start c2 (2.5, 0.0), answers SM_Plant7_463, SM_Plant8 (both plants are correct).

- **S1 ranking (`rules.candidates`)**: all objects of the matched classes (barrier and plant), sorted by straight-line distance from the instruction pose; the first one with a legal approach pose wins. The relation word 「旁邊」 is ignored (the S1g gate fails on it: G1).

  | Rank | Object | Class | Distance from start (m) |
  |---|---|---|---|
  | 1 | SM_Plant7_463 | plant | 4.74 |
  | 2 | SM_Plant8 | plant | 4.79 |
  | 3 | SM_Personenleitsystem_A2_244 | barrier | 5.65 |
  | 4 | SM_Personenleitsystem_A3 | barrier | 5.65 |
  | 5 | SM_Personenleitsystem_A10 | barrier | 5.82 |

- **What the LLM saw**: in all 36 K1 episodes the first call was `find {"label": "plant", "near": "barrier"}`, and the output (F2, ranked by distance from the nearest barrier) was SM_Plant8 0.0 m, SM_Plant7_463 0.8 m. It then chose the first entry, Plant8, in 36/36 episodes.
- **So the two rankings use different reference points.** S1 uses distance from the robot, where Plant7 is 4.74 m and Plant8 4.79 m: a 5 cm difference in opposite directions. The LLM uses distance from the barrier, where Plant8 is 0.0 m and Plant7 0.8 m.
- Both are answers, so S1's guess was correct but not the LLM's choice. S1 redirected in 12/12 episodes and was slower in 12/12 pairs (b). One redirected episode ended STUCK at 0.11 m from Plant8: the near-goal stall, `r12/STALL_DIAG.md`.

## d. Main 4 tasks: paired time saving vs S0 (12 pairs per L)

| Group | L | Median saving s | Mean s | Faster pairs | Saving % of S0 median |
|---|---|---|---|---|---|
| S1-v2.2 | 1 | 2.675 | 3.39 | 10/12 | 13.9% |
| S1-v2.2 | 2 | 3.875 | 3.15 | 10/12 | 17.7% |
| S1-v2.2 | 4 | 7.975 | 7.23 | 12/12 | 28.5% |
| S1-v2.2 | 8 | 7.275 | 6.17 | 12/12 | 18.1% |
| S1g-v2.2 | 1 | 2.2 | 1.94 | 9/12 | 11.4% |
| S1g-v2.2 | 2 | 3.75 | 3.12 | 10/12 | 17.1% |
| S1g-v2.2 | 4 | 7.775 | 5.79 | 10/12 | 27.7% |
| S1g-v2.2 | 8 | 7.25 | 5.32 | 10/12 | 18.1% |

- The saving grows from L = 1 to L = 4 (about 2.5 → 8 s) and stays at about 7.3 s at L = 8. With more time to think, more of the drive overlaps the LLM's thinking. At L = 8 the episode is bounded below by turns × L (4 × 8 = 32 s), so the drive is no longer the bottleneck.
