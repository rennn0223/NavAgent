# Near-choice experiment: results (offline, LLM only)

- Run: 20261214T071426Z, 243 decisions; raw decisions are not committed (`results.json` is the summary).
- Predictions were committed before the run: 6eb1a58, `PREDICTIONS.md`.
- Analysis: `analyze.py`. 95% intervals are Wilson.
- **Main stratum:** the near list gives a first object different from the one with the smallest distance_m.
- **Tie stratum:** pre-registered. plant-by-reception, where Plant14/15 are both 0.0 m from the reference.

## Main stratum (pre-registered measure)

| Format | Picks first | Picks min distance_m | Neither | Prediction (first / min) | Hit? |
|---|---|---|---|---|---|
| F1 (distances shown) | 14/40 = 35% [22, 51] | 26/40 = 65% [50, 78] | 0 | 30–70% / 30–70% | Yes |
| F2 (no distance_m when near is used) | **40/40 = 100% [91, 100]** | 0/40 = 0% [0, 9] | 0 | ≥ 90% / ≤ 10% | Yes |
| F3 (F1 + "choose the first") | 20/26 = 77% [58, 89] | 6/26 = 23% [11, 42] | 0 | ≥ 80% / ≤ 20% | **No** (both just outside the predicted range) |

## Tie stratum (pre-registered, reported separately)

| Format | Picks first | Picks min distance_m |
|---|---|---|
| F1 | 0/11 | 11/11 |
| F2 | 10/10 | 0/10 |
| F3 | 0/14 | 14/14 |

## Secondary measures (identical for all three formats)

- near used on relation instructions: 60/60 (≥ 94%).
- near value valid: 100%.
- near misused on non-relation instructions: 0/21 (upper bound 15.5%).
- Valid rate: 81/81.
- These measures meet their predictions.

## Reading

- Only F2 makes the LLM reliably take the near list order (by distance to the reference object).
- When distance_m is visible, the LLM tends to pick the smallest distance from the robot, as it did in the earlier find-order experiment. This holds even with an explicit instruction (F3), and holds fully in the tie stratum.
- n per format in the main stratum differs (F3 26 vs 40) because the near call the LLM makes decides whether first ≠ min. Those cases (first = min) count as other classes.
- **事後分析** (not pre-registered): a cost of F2 is that the agent loses the distance from the robot. This matters when several objects are equally near the reference. It cannot be estimated from this experiment.
