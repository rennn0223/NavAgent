# Near-choice experiment: predictions (committed before the run, 2026-12-14)

User request 2026-12-14 round 3, item 4. Script: `run_near_choice.py`. Plan (starts, near lists, number of jobs): `plan.json`, produced by `--dry`; the script refuses to run if the plan differs.

## Run conditions

- Uses only the existing vLLM service (Qwen4-35B-A3B-FP8); the model is not started, stopped or loaded.
- No simulator experiment runs at the same time (the unstick probe will have finished first).
- Agent: S0, toolset m1n, sampling settings as in L1, no added latency.
- Memory: oracle v2.1. Offline: the pose stays fixed at the start, and the first go_to ends the decision. At most 8 turns per decision; none of the 8 being a go_to counts as "invalid".
- **Instructions come only from the development set** (`tasks_m3.json`). The N/K formal tasks are not used (the script checks this), and nothing from this experiment will be used to adjust the N/K tasks.
- Relation instructions: the 3 L2 instructions, 4 constructed starts each (see plan.json), 3 formats × 5 repeats = 180 decisions (60 per format).
- Non-relation instructions: the 7 L3–L5 instructions at their original starts, 3 formats × 3 repeats = 63 decisions (21 per format).
- Execution order is shuffled with seed 20261214.

## The three formats

- **F1**: the proposed format. With near, each object carries `distance_m` (to the robot) and `distance_from_<ref>_m`, and the list is sorted by the latter.
- **F2**: with near, `distance_m` is removed. The system prompt is identical to F1 (it still says "with ids and distances").
- **F3**: the F1 output, plus a sentence appended to rule 2 of the system prompt: ` If find was called with "near", choose the first object in its list.`

## Known before the run (stated as is)

- **l2-plant-by-reception**: Plant14 and Plant15 are both 0.0 m from the reception desk. "First" is then decided by the id tie-break, and choosing Plant15 (the one with the smallest distance_m) is also a reasonable answer. Such decisions are flagged `ref_tie` and **reported as their own stratum**, outside the main comparison. The main comparison uses only l2-sofa-by-barrier and l2-plant-by-sofa: 8 starts, 40 decisions per format.
- The constructed starts are random points on the map. Some are close to c1. All of them satisfy "first ≠ smallest displayed distance_m, a gap of at least 1.0 m, and no tie for the minimum".
- If the LLM gives a specific id as near (instead of a class), the list can differ from the planned one. Classification uses the list it actually saw. If first and minimum coincide in that list, the decision goes to "first=min".
- F2 removes the distances, yet the prompt still says "with ids and distances". This is deliberate: F2 changes only the format.

## Measures (per decision)

- **Choice class** (against the last near list before go_to):
  - main classes: first / min_distance (picked the object with the smallest distance_m) / neither;
  - listed separately: first=min, no_near_list (no near was used), invalid.
- **near format correctness**: the share of near calls whose value is a known id or class (excluding UNKNOWN_ID_OR_LABEL).
- **Relation instructions**: whether near is used (at least one find with near).
- **Non-relation instructions**: whether near is wrongly used (at least one find with near).
- All rates come with Wilson 95% CIs.

## Predictions (low confidence; misses will be reported as they are)

| Measure | F1 | F2 | F3 |
|---|---|---|---|
| Choice in main comparison: picks first | 30–70% (no confident direction; find-order picked the smallest when distances were shown) | ≥ 90% | ≥ 80% |
| Choice in main comparison: picks min distance_m | 30–70% | ≤ 10% | ≤ 20% |
| near used on relation instructions | ≥ 80% | ≥ 80% | ≥ 80% |
| near format correctness | ≥ 95% | ≥ 95% | ≥ 95% |
| near wrongly used on non-relation instructions | ≤ 5% | ≤ 5% | ≤ 5% |
| Valid rate | ≥ 95% | ≥ 95% | ≥ 95% |

Interpretation, stated in advance:
- If F1 picks min distance_m ≥ 50%, the LLM is still choosing by distance to the robot even when near is used, so F1 does not reliably give "the one next to X".
- How the format is used is the user's decision; this experiment only reports results.
