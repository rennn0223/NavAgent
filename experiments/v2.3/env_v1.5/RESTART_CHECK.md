# Environment v1.5: Nav2 restart and checks a–f (user approval 2026-12-14 round 7, item 1 (b))

## Step 1 (read only, before the change): costmap layers as running in v1.4

| | Local costmap (rolling, `odom`, 6 × 6 m) | Global costmap (`map`) |
|---|---|---|
| Plugin order | front_3d_lidar_layer (Voxel), front_2d_lidar_layer, back_2d_lidar_layer, inflation_layer, **static_map_layer (last)** | static_layer, obstacle_layer, inflation_layer |
| Scan layers | combination_method 1 (Max) each; only `/carter1/scan` publishes (the 2D lidar topics have no publisher) | obstacle_layer combination_method 1 (Max) |
| Static layer | `use_maximum: False` (node parameter) | `use_maximum: False`, but first |
| Inflation | 4th of 5 (radius 0.8, scaling 0.3) | last (radius 1.0, scaling 0.3) |
| Keepout | costmap filter `keepout_filter` (applied after all plugins) | same filter |
| Footprint padding | 0.03 | 0.25 |

- Local: the static layer is last and overwrites the master grid in a rolling window, so scan marks off the static
  map and all inflation were erased (round 6 check d; v1.4 snapshots below: 0 inscribed / inflated cells in the local
  costmap at all 4 poses). Keepout survived (filter after plugins).
- Global: no overwrite problem (static first, scan layer Max, inflation last); not changed. Observation: at the plant,
  the global costmap had 1 lethal cell off the static map from the scan (weak evidence, the plant pot is mapped).

## Restart

v1.5 config committed before the restart (3cf95c0). No other user, runner or ROS client; running parameters exported
before (`a05d6a43…`). v1.4 costmap snapshots taken before the change (`snap_v1.4_before.json`). Nav2 stopped and
started 23:16 Taiwan time with the same command as v1.4 (`env_v1.4/STARTUP.md`); simulator not restarted; model
service untouched. Fingerprint after: `8767e3a0…`; full diff = local costmap `plugins` only (`nav2_params_v1.5.json`).

## Checks

| Check | Result | |
|---|---|---|
| a. scan 360° | 723 beams, 359.9° | OK (V) |
| a. rear body returns | rear < 0.5 m: 0 in each of 10 scans | OK (V) |
| a. subscribers | amcl, local_costmap, global_costmap, collision_monitor on `/carter1/scan`; AMCL `createLaserObject` | OK (V) |
| a. fingerprint | `8767e3a0560923c0f31822c420a89c9a9fda583669e427470b1ff063191af586` | OK (V) |
| b. census | simulator not restarted: same census as round 6, 1093 / 1097 (4 doors without collider) | OK (same session) |
| c. contact | wall `SM_Wall_6m44`, 0.1 m/s: `found` events recorded (`wheel_right`); footprint clearance at the event −0.012 m (also the minimum over all objects) | OK (V) |
| d. rear marking | backing: 49 rear beams (±180°) end in the plant box; voxel layer 20 columns in the box (7 off the static map); master local costmap: 192 cells ≥ inscribed in the box, **124 off the static map** (v1.4: 0). Facing: 42 beams, 23 columns (12), 223 cells, 155 off | OK (V) |
| e. plant `SM_Plant12` | local: lethal cells off the static map 0 → **5**, inflated / inscribed cells within 0.8 m of them 1313 (v1.4: no inflation anywhere); global: 6 → 6 off-static lethal cells, inflation present (unchanged) | OK (V) |
| f. static objects (sofa `SM_Sofa6_328`, sofa `SM_Sofa4_326`, wall `SM_Wall_2m5_347`) | global: lethal cells identical (Jaccard 1.000 / 0.996 / 1.000), inflation identical. Local: static lethal cells kept 98.4 % / 100 % / 78.1 %; the wall's "lost" cells are the same line one 5 cm cell over (rolling-window grid alignment differs between the two Nav2 sessions; now 99 = inscribed next to the shifted 100 line), Sofa6's 25 lie outside the local window. Local inflation 0 → 1392 / 3292 / 3043 cells: the intended change | OK (V), local inflation differs by design |

`compare_snaps.py` → `compare_ef.json` (patches: `snap_v1.4_before.json`, `snap_v1.5_after.json`, 1 m around each box).

## Observations (not checks)

- Contact events while idle: after round 6 check d the robot stood 1.16 m (front edge) from `SM_Plant12`; at sim
  1570.85 s (about 22:12 Taiwan time, no script of mine running) two `found` events `wheel_right` – `SM_Plant12/SM_Plant02`
  (separation 0.024 m) appeared, `lost` only when the robot was teleported away for check c (sim 4721 s). The robot was
  not seen moving while idle afterwards (60 s, pose unchanged to 0.1 mm). Cause unknown; not investigated further.
- From the first contact on, the simulator log carries a PhysX warning
  `PxShape::getMaterialFromInternalFaceIndex received 0xFFFFffff as input - returning NULL.` about 17,000 times a minute
  while a contact persists (simulator log in the scratch directory, not in the repo; rate 46 fps unchanged).
