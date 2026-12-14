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

## Amendment (user decision 2026-12-14 round 7, step 3; made before the first E1 episode)

- **Environment changed to v1.5** before any E1/E2 episode: local costmap layer order fixed (static first, scan layers,
  inflation last), because round 6 check d showed the v1.0–v1.4 local costmap erased every scan mark off the static
  map and all inflation (`experiments/CONDITIONS.md` v1.5; `env_v1.5/RESTART_CHECK.md`). Nav2 fingerprint `8767e3a0…`.
- **Prediction numbers P1–P4 are unchanged.**
- **E1 vs v2.2 now differs in two things at once: the 360° scan (v1.4) and the local costmap layer fix (v1.5).**
  Differences cannot be attributed to either one alone.
- Runs: `run_v14_base.sh` with EXPECT_ENV=1.5, output `runs/v15_E1`, `runs/v15_E2`.
- SHA-256 of this file before the amendment: `b175e3bffd675ebdd51a76ffd54a755aadfeb372fd970f136b2da4a276a4ba2d`
  (round 5); after: in `PREDICTIONS_E1_E2.sha256` (the old line is kept there).
