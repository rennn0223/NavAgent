# N/K approach re-check and S1 recompute under the final conditions (round 12, 2026-12-15)

Not experiment episodes; truth for evaluation only. Environment v1.7 (fingerprint `ce917dcd…`), oracle memory v2.1,
approach `path-binned` + retry 2.

## S1 speculative target and S1g gate, recomputed (`recompute_s1.py` → `recompute_s1.json`)
Reset to the task start, AMCL estimate as reference, `rules.candidates` + `GoalValidator.approach` as in
`Agent._speculate`; `rules.gate` for S1g.

| Task | Start | Classes | S1 target (recomputed) | `s1_guess` in tasks_nk 0.3.0 | In answers | S1g gate |
|---|---|---|---|---|---|---|
| N1 | c2 | sofa, table | SM_Sofa8_330 | same | no | fail G1 |
| N3 | c3 | sofa, table | SM_Sofa11_333 | same | no | fail G1 |
| N4 | c1 | barrier, plant | SM_Personenleitsystem_A_238 | same | no | fail G1 |
| K1 | c2 | barrier, plant | SM_Plant7_463 | same | yes | fail G1 |

No difference from the task file: tasks_nk.json stays 0.3.0 (`8bb8b3c5…`).

## Approach re-check: Nav2 goals only, 2 runs per object (`approach_probe.py --plan nk` → `nk_approach_probe.jsonl`)
Criterion (user): any answer object 0/2 → do not start the formal round.

| Task | Object | Role | Reached | Recoveries | Time (s) | End dist true / AMCL (m) | Min clearance (m) | Contact / near | Retries |
|---|---|---|---|---|---|---|---|---|---|
| N1 | SM_Sofa6_328 | 答案 | 2/2 | 0, 6 | 31.1, 100.2 | 0.58 / 0.51, 0.57 / 0.45 | 0.276 | 0 / 0 | 0 |
| N1 | SM_Sofa7_329 | 答案 | 2/2 | 1, 0 | 43.4, 37.3 | 0.48 / 0.35, 0.50 / 0.37 | 0.165 | 0 / 0 | 0 |
| N1 | SM_Sofa8_330 | S1 推測 | 2/2 | 3, 3 | 51.1, 46.7 | 0.63 / 0.52, 0.67 / 0.52 | 0.354 | 0 / 0 | 0 |
| N3 | SM_Sofa6_328 | 答案 | 2/2 | 1, 3 | 41.9, 60.0 | 0.55 / 0.46, 0.53 / 0.45 | -0.5 | 0 / 0 | 0 |
| N3 | SM_Sofa7_329 | 答案 | 2/2 | 1, 3 | 38.7, 69.2 | 0.53 / 0.42, 0.51 / 0.37 | -0.5 | 0 / 0 | 0 |
| N3 | SM_Sofa11_333 | S1 推測 | 2/2 | 1, 0 | 32.7, 24.0 | 0.63 / 0.54, 0.62 / 0.54 | 0.083 | 0 / 0 | 0 |
| N4 | SM_Plant7_463 | 答案 | 2/2 | 0, 5 | 42.2, 95.4 | 0.37 / 0.40, 0.39 / 0.37 | -0.246 | 0 / 0 | 0 |
| N4 | SM_Plant8 | 答案 | 2/2 | 3, 0 | 56.4, 28.3 | 0.56 / 0.42, 0.51 / 0.44 | 0.241 | 0 / 0 | 0 |
| N4 | SM_Personenleitsystem_A_238 | S1 推測 | 2/2 | 0, 4 | 17.2, 54.3 | 0.51 / 0.53, 0.51 / 0.52 | 0.258 | 0 / 0 | 0 |
| K1 | SM_Plant7_463 | 答案 | 2/2 | 3, 0 | 40.2, 16.6 | 0.37 / 0.40, 0.35 / 0.41 | 0.188 | 0 / 0 | 0 |
| K1 | SM_Plant8 | 答案 | 2/2 | 0, 0 | 18.9, 17.4 | 0.52 / 0.43, 0.51 / 0.42 | 0.277 | 0 / 0 | 0 |

**22/22 reached; no answer object below 2/2 → formal round may start.** No contact or near-contact event, no retry used,
no run ended > 1.0 m away. Negative minimum clearance (N3 sofas −0.5 m, N4 Plant7 −0.25 m) is the box clearance
against over-sized object boxes (coffee-table group, plant), with no contact event, as in rounds 7 and 10.
