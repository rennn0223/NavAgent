# E3 results: v2.3 baseline on environment v1.7 (round 11, 2026-12-15)

Predictions: `PREDICTIONS_E3.md` (SHA-256 `b205335db55b8daabded64fc67642bccf320888ad89ac6cbe8e550771159e954`, commit
faeb27e, committed before the first episode). Run: `run_e3.sh`, 2026-12-15 11:03–11:42 UTC, 9 cells × 5 tasks = 45
episodes, every cell passed `check_run.py` (environment 1.7, fingerprint `ce917dcd…`, contacts on, approach
`path-binned:2`); no stop, no retry. Logs: `experiments/nav2_agent/runs/v17_E3/` (not committed). Tables:
`analyze_e3.py` → `results/e3.json` (事後分析 of logs; truth for evaluation only).

## Predictions
| # | Prediction | Result | |
|---|---|---|---|
| P1 | main 4: success ≥ 11/12 and 謊報 ≤ 1 per group | S0 12/12, 0; S1-v2.2 12/12, 0; S1g-v2.2 12/12, 0 | **hit** |
| P2 | S1-v2.2 first go_to = S0 majority ≥ 11/12 | 12/12 (S1g-v2.2, recorded: 12/12) | **hit** |
| P3 | deviation = 0 per group | 0 / 0 / 0 | **hit** |
| P4 | info-desk final |cross-track| median < 0.56 m (9 episodes) | **0.240 m** | **hit** |
| P5 | arrivals with true distance > 1.0 m = 0 (45 episodes) | 0 | **hit** |
| P6 | contact episodes S1-v2.2 ≤ S0 | 0 vs 0 (S1g-v2.2 0) | **hit** |

## Cells (run order; main 4 tasks per cell, info-desk separately)
| # | rep | group | main 4 success | 謊報 | blocking med | episode sim s med | info-desk success | info-desk \|cross\| (m) | info-desk sim s | min clearance (m, all 5) | contact / near |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1 | S0 | 4/4 | 0 | 0.299 | 27.3 | ✔ | 0.26 | 29.7 | 0.056 | 0 / 0 |
| 2 | 1 | S1-v2.2 | 4/4 | 0 | 0.009 | 17.5 | ✔ | 0.25 | 17.2 | 0.050 | 0 / 0 |
| 3 | 1 | S1g-v2.2 | 4/4 | 0 | 0.024 | 19.6 | ✔ | 0.23 | 17.9 | 0.083 | 0 / 0 |
| 4 | 2 | S1-v2.2 | 4/4 | 0 | 0.013 | 19.3 | ✔ | 0.27 | 21.9 | 0.079 | 0 / 0 |
| 5 | 2 | S1g-v2.2 | 4/4 | 0 | 0.057 | 21.6 | ✔ | 0.22 | 21.4 | 0.102 | 0 / 0 |
| 6 | 2 | S0 | 4/4 | 0 | 0.285 | 28.8 | ✔ | 0.24 | 29.6 | 0.063 | 0 / 0 |
| 7 | 3 | S1g-v2.2 | 4/4 | 0 | 0.057 | 21.5 | ✔ | 0.26 | 21.6 | 0.072 | 0 / 0 |
| 8 | 3 | S0 | 4/4 | 0 | 0.304 | 26.9 | ✔ | 0.24 | 29.4 | 0.077 | 0 / 0 |
| 9 | 3 | S1-v2.2 | 4/4 | 0 | 0.047 | 20.2 | ✔ | 0.21 | 21.3 | 0.049 | 0 / 0 |

## Per group (main 4 tasks, 12 episodes each; info-desk 3 each)
| Group | success | 謊報 | blocking med | episode sim s med | min clearance min (m) | 外框重疊 | contact / near-contact eps | approach retries | info-desk 3/3, \|cross\| med |
|---|---|---|---|---|---|---|---|---|---|
| S0 | 12/12 | 0 | 0.292 | 27.9 | 0.056 | 0 | 0 / 0 | 0 | 0.240 m |
| S1-v2.2 | 12/12 | 0 | 0.013 | 19.0 | 0.049 | 0 | 0 / 0 | 0 | 0.254 m |
| S1g-v2.2 | 12/12 | 0 | 0.035 | 21.0 | 0.072 | 0 | 0 / 0 | 0 | 0.232 m |

Reference (E2, v1.5, same agent conditions except approach rule; S0 / S1-v2.2 × 2 reps): blocking 0.294 / 0.020,
episode sim s 33.1 / 25.0, main-4 success 6/8 / 8/8, info-desk |cross| 0.57 / 0.53 m.

* First go_to in all 36 main-4 episodes: reception-from-c2 → ReceptionInscription2, sofa-behind → Sofa9, sofa-from-c2
  → Sofa8, sofa-from-c3 → Sofa11 (the L1 / v2.2 choices).
* E3 differs from E2 in three things at once (v1.6 odometry, v1.7 AMCL alpha, P2 + retry 2): the shorter episodes and
  the lower info-desk error cannot be attributed to one of them.
* No approach retry was used; no contact or near-contact episode; minimum footprint clearance ≥ 0.049 m.

## Gate 2 extrapolation base (for the v2.3 prediction draft; `gate2_extrapolate.py`, 事後分析)
§4 formula with K·s estimated per episode at L = 4 (B(L) = B4·L/4, T(L) = T4 + W4·(L−4)/4; median over the 12 main-4
episodes per group): `results/gate2_e3.json`. Checked on v2.2 data (predict v2.2 L = 1, 2, 8 from v2.2 L = 4;
`results/gate2_validate_v22.json`): S0 error ≤ +0.015 share and ≤ 0.3 s; S1-v2.2 / S1g-v2.2 at L = 1, 2 ≤ 0.007 share;
**at L = 8 both S1 groups are under-predicted by 0.067–0.098 share and 3.6–7.4 s** (the robot arrives before the
8 s call ends and waits, so s grows with L, against §4 assumption 1).
