# Environment v1.6: Nav2 restart checks (round 11, 2026-12-15)

Change: `controller_server.odom_topic: chassis/odom` (`navagent/config/nav2_carter1.yaml`, commit 4f57131, committed
before the restart). Simulator not restarted (round 10 session, `--contacts`). Model service untouched.

Procedure (same as rounds 7 and 10): no other users or clients running; running parameters exported before the stop
(22 nodes, fingerprint `8767e3a0…` = v1.5); Nav2 log saved; Nav2 stopped and started again in tmux session `nav`
(18:26 Taiwan time, both lifecycle managers active); parameters exported again.

| Check | Result | Reference (round 10, v1.5) |
|---|---|---|
| a. scan / subscribers / fingerprint | 723 beams, 360.0°, 0 rear returns < 0.5 m; `/carter1/scan` read by amcl, collision_monitor, both costmaps; **fingerprint `d9f3b35c9b2ac879dfb57fd03ea134b36ed3f0dacfb71c08fa3701ce4d43b2e1`**, 22 nodes; the only parameter difference to v1.5 is `controller_server.odom_topic odom → chassis/odom` (`check_a.json`, `nav2_params_v1.6.json`) | 723, 360°, 0; `8767e3a0…` |
| b. collider census | unchanged (simulator not restarted): 1093 / 1097 | 1093 / 1097 |
| c. wall bump | 2 found events; footprint clearance at event −0.008 m, end −0.012 m | 2 events; 0.001 / −0.012 |
| d. rear marks (backing / facing) | beams 48 / 42; voxel columns 19 (5 off static) / 23 (11); local lethal 178 (110) / 219 (151) | 48 / 42; 19 (6) / 23 (13); 178 (110) / 218 (150) |
| e/f. costmap patches vs round 10 | global lethal Jaccard 1.000 / 0.989 / 0.988 / 1.000; local 0.976 / 0.892 / 0.974 / **0.518 (SM_Plant12)**: 0.912 after a one-cell shift (+1 row), the same one-cell offset of the rolling local grid seen in round 7; off-static lethal Plant12 local 6 → 4, global 5 → 5 | — |
| odometry read by controller_server | `/carter1/chassis/odom` subscribers: controller_server, bt_navigator; publisher Isaac, ~45 Hz; `/carter1/odom` no longer exists. While moving (405 samples, odometry median 0.78 m/s) the first step of DWB's best trajectory runs at median **0.86 m/s**; with a zero start velocity it would be capped at 2.5 m/s² × dt ≈ 0.13 m/s; 97.8 % of samples exceed that cap (`odom_check.json`) | v1.5: no publisher, DWB start velocity 0 |

All checks normal → v1.6 kept.

## Probes (Nav2 goals only, no LLM, not experiment episodes; P2 + retry 2)
`results/approach_probe_v16.jsonl`, `probe_compare_v16.json` (`compare_probe.py`). v1.5 = round 10 runs of the same
targets (reception: P2 + retry 2; info-desk: P2, no retry variant was run there; sofas: P2, 1 run each).

| Target | Env | Reached | Recoveries med (max) | Time med | Min clearance | End dist true / AMCL | > 1 m | Contact / near | End AMCL err along / cross / head |
|---|---|---|---|---|---|---|---|---|---|
| reception-from-c2 | v1.5 | 5/5 | 1 (6) | 31 s | 0.26 | 0.50 / 0.52 | 0 | 0 / 0 | +0.01 / +0.15 / −2.2° |
| | v1.6 | 5/5 | 3 (6) | 57 s | 0.25 | 0.52 / 0.53 | 0 | 0 / 0 | −0.01 / +0.13 / −2.0° |
| info-desk | v1.5 | 3/3 | 1 (14) | 21 s | 0.20 | 0.75 / 0.53 | 0 | 0 / 0 | +0.09 / +0.53 / +7.6° |
| | v1.6 | 2/3 | 16 (17) | 219 s | 0.34 | 0.63 / 0.49 | 0 | 0 / 0 | +0.19 / +0.03 / +1.3° |
| Sofa11 from c3 | v1.5 | 0/1 | 17 | 234 s | 0.00 | 0.67 / 0.42 | 0 | 0 / 0 | −0.41 / −0.17 / +1.7° |
| | v1.6 | 2/3 | 0 (17) | 21 s | 0.07 | 0.70 / 0.55 | 0 | 0 / 0 | +0.15 / −0.07 / −0.5° |
| Sofa9 (sofa-behind) | v1.5 | 1/1 | 0 | 18 s | 0.37 | 0.52 / 0.54 | 0 | 0 / 0 | −0.03 / −0.07 / +0.9° |
| | v1.6 | 2/2 | 0 (0) | 17 s | 0.34 | 0.50 / 0.54 | 0 | 0 / 0 | −0.04 / −0.05 / +1.4° |
| Sofa8 (sofa-from-c2) | v1.5 | 1/1 | 0 | 19 s | 0.41 | 0.79 / 0.48 | 0 | 0 / 0 | +0.24 / −0.27 / −3.6° |
| | v1.6 | 2/2 | 4.5 (6) | 65 s | 0.37 | 0.77 / 0.47 | 0 | 0 / 0 | +0.27 / −0.16 / −2.3° |

* v1.6 total 13/15 reached; the two failures (info-desk rep 3, Sofa11 one run) ended 0.63 m / 0.7 m from the box
  after 16–17 recoveries. No run ended > 1.0 m away; no contact or near-contact run.
* In v1.6 the recoveries come from the controller's progress checker near the goal ("Failed to make progress":
  < 0.5 m moved in 10 s), 45 times in the first 11 runs; a new FollowPath then starts and usually reaches the goal
  (Nav2 log). Small samples (1–5 runs per target); the time and recovery differences are recorded, not explained yet.

## Extra near-contact stop (user decision 2026-12-15 item 3, report only)
`contact_validation.py --near-only`: robot teleported facing wall SM_Wall_6m44, stood 5 s.
gap 0.021 → truth footprint clearance 0.021 m: no event. gap 0.015 → clearance 0.015 m: no event
(`contact_near_0.02.json`, `contact_near_0.015.json`).
