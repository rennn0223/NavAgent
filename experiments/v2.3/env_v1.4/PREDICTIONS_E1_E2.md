# Environment v1.4 baselines: predictions (user decision 2026-12-14 round 5, step 3)

Committed and hashed before the first E1 episode. Predictions are the user's; definitions follow `experiments/v2.2/REPORT.md`.

## E1: the environment's effect (v2.2 conditions on environment v1.4)

- Conditions as v2.2: m1 toolset (0.1.0), `--arrival-poll`, `--reset-mode converge`, no unstick, memory v2.1, the 5 v2.2 tasks.
  Added for measurement only: `--contacts`.
- Cells: S0 and S1-v2.2 × L = 4, 8 × 5 tasks × 3 repetitions = 60 episodes (`run_v14_base.sh` MODE=E1).
- v2.2 reference (same groups and L, `experiments/v2.2/results/episodes_v22.csv`): info-desk final AMCL error median **0.890 m**
  (12 episodes); main 4 tasks success 12/12 in every (group, L) cell; S1-v2.2 deviation 0/24; S0 deviation 0/24.

| # | Prediction | Measure |
|---|---|---|
| P1 | info-desk final AMCL error median (12 episodes, both groups and L) **< 0.890 m** | summary `est_err_m` |
| P2 | main 4 tasks success **≥ 11/12** in each (group, L) cell | `success` |
| P3 | S1-v2.2 first goal = S0 majority first goal (same task) **≥ 22/24** (main 4 tasks, both L) | first `go_to` id |
| P4 | deviation (first go_to ≠ instruction-pose expected choice; `analyze_v22.py`) **= 0** in both groups (main 4 tasks, 24 each) | |

Recorded, not predicted: info-desk success, false arrivals (謊報), final AMCL error cross-/along-track, minimum clearance,
外框重疊 episodes, contact episodes, episode time, blocking wait share, STUCK.

Note (step 1, `diag/static_replay/RESULTS.md`, inference): the static replay found no 180°/360° difference in where the scan
matches best, so P1 tests whether the rear half helps while moving.

## E2: baseline for the v2.3 predictions (record only)

- Conditions: m1n 0.3.0 + F2, `--unstick`, `--reset-mode converge-sim`, `--arrival-poll`, memory v2.1, the 5 m1 tasks, `--contacts`.
- Cells: S0 and S1-v2.2 × L = 4 × 5 tasks × 2 repetitions = 20 episodes (`run_v14_base.sh` MODE=E2).
- Runs only if Gate 1 v2 passed (point estimate ≤ 0.05). No predictions.

## Common

- Order: L ascending; within an L, repetitions 1..n; group order rotates by repetition. One directory per cell.
- Stop: infrastructure errors or errors outside the rules stop the segment for a report; at most one retry. R1 / R2 recorded only.
- No N/K tasks, no 360-episode formal round.
