# Environment v1.7: Nav2 restart checks (round 11, 2026-12-15)

Change: AMCL `alpha1`–`alpha4` 0.2 → 0.05 (`navagent/config/nav2_carter1.yaml`, commit d29288d, committed before the
restart). Simulator not restarted. Model service untouched. Same procedure as v1.6: no other users or clients;
parameters exported before the stop (fingerprint `d9f3b35c…` = v1.6, 22 nodes); Nav2 log saved; Nav2 restarted in tmux
session `nav` (18:57 Taiwan time, both lifecycle managers active); parameters exported again.

| Check | Result | Reference (v1.6) |
|---|---|---|
| a. scan / subscribers / fingerprint | 723 beams, 360.0°, 0 rear returns; scan read by amcl, collision_monitor, both costmaps; **fingerprint `ce917dcd14adccbca52b23c5cef4875508ae29a81904c749c8acfbac00349cba`**, 22 nodes; only differences to v1.6: `amcl.alpha1`–`alpha4` 0.2 → 0.05 (`check_a.json`, `nav2_params_v1.7.json`) | `d9f3b35c…` |
| b. collider census | unchanged (simulator not restarted): 1093 / 1097 | same |
| c. wall bump | 2 found events; footprint clearance at event −0.012 m, end −0.012 m | 2; −0.008 / −0.012 |
| d. rear marks (backing / facing) | beams 48 / 42; voxel columns 19 (6 off static) / 23 (11); local lethal 187 (119) / 219 (151) | 48 / 42; 19 (5) / 23 (11); 178 (110) / 219 (151) |
| e/f. costmap patches vs v1.6 | global lethal Jaccard 1.000 / 0.992 / 0.985 / 0.986; local 0.981 / 0.938 / 0.956 / 0.507 (SM_Plant12: 0.915 after a one-cell shift; 0.961 against round 10 without shift, the rolling grid's one-cell offset as before); Plant12 off-static lethal local 4 → 5, global 5 → 6 | — |

All normal → v1.7 kept.

## Check g: info-desk and sofa-from-c2, 2 Nav2 drives each (P2 + retry 2; not experiment episodes)
`results/check_g_v17.jsonl`; end AMCL error = estimate − truth, along / across the true heading at the end.

| Route | Env | Run | Result | Recoveries | Time | Along | Cross | Heading |
|---|---|---|---|---|---|---|---|---|
| info-desk | v1.6 | 1 | reached | 1 | 37 s | +0.28 | −0.03 | +1.3° |
| | v1.6 | 2 | reached | 17 | 219 s | +0.12 | +0.17 | +1.7° |
| | v1.6 | 3 | failed | 16 | 230 s | +0.19 | +0.03 | +0.7° |
| | **v1.7** | 1 | reached | 5 | 81 s | +0.12 | −0.02 | −1.0° |
| | **v1.7** | 2 | reached | 1 | 18 s | +0.10 | +0.23 | +1.8° |
| sofa-from-c2 | v1.6 | 1 | reached | 3 | 45 s | +0.23 | −0.14 | −2.3° |
| | v1.6 | 2 | reached | 6 | 84 s | +0.31 | −0.19 | −2.4° |
| | **v1.7** | 1 | reached | 0 | 20 s | +0.12 | +0.01 | −0.6° |
| | **v1.7** | 2 | reached | 3 | 48 s | +0.09 | −0.08 | −1.0° |

Reference: E1 (v1.5) info-desk final cross-track median 0.52–0.57 m; round 10 v1.5 probes info-desk +0.53 m / +7.6°.
Already in v1.6 the info-desk end cross error was small (−0.03…+0.17 m); v1.7 keeps it small and lowers along and
heading error on sofa-from-c2. 2–3 runs per route; recorded only.
