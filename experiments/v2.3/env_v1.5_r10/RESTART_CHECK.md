# Round 10: simulator + Nav2 restart, checks a–f, contact validation (user approval 2026-12-15)

Environment stays **v1.5** (fingerprint `8767e3a0…`). The only code change in the simulator is the contact logging
(PERSIST pair lines, commit baecb06, before the restart). Model service untouched.

## Restart

- The simulator had been stopped at 07:13 Taiwan time (SIGTERM from another session, not from this work). Nav2 (v1.5,
  started round 7) was still running but its main container no longer answered on the ROS graph (a running-parameter
  export before the restart reached 4 nodes only; not usable for comparison — the round 7 export `8767e3a0…` is the
  reference).
- No other login session; no runner or ROS client of this project running. tmux sessions survive a disconnect
  (`Linger=yes`, logind `KillUserProcesses` not set).
- Old logs kept in the scratch directory (not in the repo). Nav2 stopped (Ctrl-C), simulator started 16:33 Taiwan time
  with the round 7 command (`env_v1.4/STARTUP.md`, `--contacts`), then Nav2 with the same v1.5 launch command.

## Checks

| Check | Result | |
|---|---|---|
| a. scan | 723 beams, 360.0°; rear returns < 0.5 m: 0 in each of 10 scans; subscribers amcl, local/global costmap, collision_monitor | OK |
| a. fingerprint | `8767e3a0560923c0f31822c420a89c9a9fda583669e427470b1ff063191af586` (22 nodes) | OK |
| b. census | 1093 / 1097 objects with collider (4 doors), as rounds 6/7 | OK |
| c. contact | wall `SM_Wall_6m44`, 0.1 m/s: 2 `found` (wheels, separation 0.0105 / 0.0107), clearance at the event 0.001, end −0.012; **new pair line**: wheel_left max impulse 5.55, min separation −0.0 | OK |
| d. rear marking | backing: 48 beams in the plant box, voxel 19 columns (6 off static), local lethal in box 178 (110 off static); facing: 42 / 23 (13) / 218 (150). Round 7: 49 / 20 (7) / 192 (124); 42 / 23 (12) / 223 (155) | OK |
| e. plant | local lethal off static 5 → 6, global 6 → 5 (vs round 7) | OK |
| f. static objects | global lethal Jaccard 1.000 / 0.993 / 0.985 (Sofa6 / Sofa4 / Wall_2m5), local 0.98 / 0.95 / 0.821 (wall: the one-cell rolling-window shift seen in round 7); inflation counts within 3 % | OK |

Files: `check_a.json`, `check_c.json`, `check_d.json`, `check_snap.json`, `compare_ef_r10.json` (before = round 7
`env_v1.5/snap_v1.5_after.json`).

## Contact validation (not part of any experiment)

`contact_validation.py` → `contact_validation.json`.

| Trial | found / lost | Pairs (body: max impulse, min separation, PERSIST steps) | Trial max impulse | Trial min separation |
|---|---|---|---|---|
| check c bump (0.1 m/s) | 2 / 2 | wheel_left 5.548, −0.0, 231; wheel_right 0.0, 0.0013, 230 | 5.548 | −0.0 |
| bump 1 (0.1 m/s) | 2 / 2 | wheel_right 0.424, −0.0, 240; wheel_left 0.0, 0.0052, 237 | 0.424 | −0.0 |
| bump 2 (0.1 m/s) | 2 / 2 | wheel_right 0.482, −0.0, 248; wheel_left 0.0, 0.0061, 244 | 0.482 | −0.0 |
| stop 0.05 m (truth clearance 0.044 m, 5 s) | 0 / 0 | – | – | – |

- In every bump exactly one wheel pair carries impulse > 0 with separation ≤ 0; the other wheel is reported as a pair
  inside the contact offset (separation 0.001–0.006 m) with impulse 0.
- The 0.05 m stop is outside the contact offset: no event at all. It does not test the "found but not touching" case
  (rounds 6/7 near-contacts had FOUND separations 0.013–0.027 m).
