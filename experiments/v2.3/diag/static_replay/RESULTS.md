# Step 1: static scan replay (2026-12-14 round 5, before the v1.4 restart) — 事後分析

User decision 5 (round 5): replay static scans on the info-desk route and on one low-error route, and compare AMCL matching across
front 180° / 360° × current map / map + unmapped objects (offline, the official map unchanged).

## Data

- No route clouds had been recorded before, so `record.py` recorded them with the **running pre-restart simulator**
  (environment v1.3; Nav2 parameters untouched, no driving).
  - It teleported carter1 through the simulator's reset file to points every 1 m along the truth path of one v2.2 S0 episode per route:
    info-desk (`v22/L4_rep1_S0`, 7 points) and sofa-from-c2 (same cell, 8 points). Heading = path direction ±0.4 m.
  - It waited 2 s and saved 3 raw `/carter1/front_3d_lidar/lidar_points` frames per point (45,600–47,000 points each, 360°).
  - The raw clouds stay in the scratch directory (not pushed); `poses.json` keeps the points and truth poses.
- `match.py`:
  - converts each cloud like `pointcloud_to_laserscan` (heights −0.4..1.5 m relative to the lidar, range 0.05–100 m, 0.0087 rad bins, nearest return)
    with angle ±90° (current) or ±180° (R1);
  - subsamples to AMCL's `max_beams` 360 (180°: 362 beams; 360°: every 2nd bin, 362 beams);
  - scores poses with AMCL's likelihood-field model and the running parameters
    (σ_hit 0.2, z_hit 0.5, z_rand 0.5, range_max 100, likelihood max distance 2.0; weight = Σ pz³);
  - grid search around truth: x, y ±0.8 m step 0.025 m, yaw ±5° step 0.5°; median over the 3 frames;
  - map: `office_v1.3` as is, or with every floor object in the scan's height band whose box outline is < 30 % occupied in the map filled in
    (189 boxes: information desks, plants, desks, tables, chairs, barriers, boxes, some walls/doors/pillars/glass walls the outline test counts as unmapped).

## Result (V for the computation; what it means is I)

Offset of the best-scoring pose from truth (m; along = direction of travel, cross = left positive), median and max |·| over the route points,
and the score at a fixed offset relative to the score at truth (median over points; lower = sharper peak):

| Route | Sector | Map | Along med | Along max | Cross med | Cross max | cross 0.4 | cross 0.8 | along 0.4 | along 0.8 |
|---|---|---|---|---|---|---|---|---|---|---|
| info-desk | 180 | map | −0.024 | 0.034 | −0.021 | 0.041 | 0.59 | 0.41 | 0.56 | 0.39 |
| info-desk | 180 | map+objects | 0.000 | 0.021 | 0.000 | 0.034 | 0.78 | 0.67 | 0.76 | 0.67 |
| info-desk | 360 | map | −0.035 | 0.054 | −0.009 | 0.027 | 0.54 | 0.36 | 0.52 | 0.38 |
| info-desk | 360 | map+objects | −0.031 | 0.035 | 0.012 | 0.016 | 0.70 | 0.58 | 0.72 | 0.59 |
| sofa-from-c2 | 180 | map | 0.020 | 0.033 | 0.004 | 0.043 | 0.54 | 0.41 | 0.56 | 0.41 |
| sofa-from-c2 | 180 | map+objects | 0.013 | 0.049 | 0.000 | 0.049 | 0.69 | 0.56 | 0.68 | 0.55 |
| sofa-from-c2 | 360 | map | −0.020 | 0.025 | −0.010 | 0.018 | 0.52 | 0.40 | 0.54 | 0.40 |
| sofa-from-c2 | 360 | map+objects | −0.010 | 0.035 | 0.004 | 0.023 | 0.69 | 0.57 | 0.69 | 0.55 |

1. **V: in all four conditions on both routes, the static scan's best match is within 5.4 cm (along) and 4.9 cm (cross) of truth**,
   at every point including info-desk 4–7 m, where the v2.2 episodes had a median cross-track error of 0.55–0.84 m.
2. **V: info-desk and sofa-from-c2 have the same peak sharpness** (score at 0.8 m off: about 0.40 of the peak in both).
3. **V: 360° sharpens the peak only a little** (cross 0.8 m: 0.41 → 0.36 on info-desk). Adding the unmapped objects makes it flatter, not sharper.
4. **I: the static map/scan agreement does not explain the info-desk drift.** Neither the 180° sector, nor unmapped objects, nor a map
   misalignment shifts the best match at standstill. What remains is dynamic (untested):
   - the scan taken while moving (timestamp/transform skew at 0.68 sim rate, transform_tolerance 0.01);
   - odometry error during forward driving on this route;
   - AMCL's weak correction: with a peak this flat (and Nav2 AMCL adds 1.0 to Σ pz³, flatter still), a 0.8 m offset keeps
     about half the weight, so the filter follows odometry more than the scan;
   - AMCL's update thresholds (0.25 m / 0.2 rad) and particle count.
5. **I: so R1 (360°) is not expected to remove the info-desk drift by itself**; E1 tests this directly.

Limits: one episode's path per route; standstill only; the grid covers ±0.8 m around truth (a farther secondary peak would not be seen);
the AMCL model is re-implemented, not the AMCL node.
