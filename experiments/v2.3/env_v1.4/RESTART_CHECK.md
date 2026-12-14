# Step 2: restart and checks (2026-12-14 round 5, approved combined restart)

Sequence (Taiwan time): Nav2 stopped 19:58, simulator stopped 19:59 (`navagent_sim` exit within 3 s), simulator started
with `--contacts` 19:59, Nav2 started with the v1.4 launch 19:59 (all managed nodes active 20:00).
Model service untouched (`qwen4-vllm` up 28 h throughout). Before: no other runner/ROS client in the graph; one idle SSH
shell (pts/6, LAN) with no ROS or simulator process.

| Check | Result | |
|---|---|---|
| `/carter1/scan` is 360° | angle −3.1416..3.1416, 723 beams, sector 359.9° | **OK** (V) |
| Rear half hits the robot body | rear returns < 0.5 m: **0** in each of 10 scans; nearest rear return 1.99 m (front 1.86 m); raw cloud: 1 point within 0.5 m horizontally, 0 rear points within 0.8 m | **OK** (V; one standstill pose) |
| AMCL receives the scan | subscribed; log `createLaserObject` (created on the first scan); initial pose set | **OK** (V) |
| Local / global costmap receive it | both subscribed; no observation-timeout warning in the Nav2 log | **OK** for subscription (V); that rear points are marked was not isolated from the static layer (I) |
| collision_monitor receives it | subscribed; no source-timeout warning | **OK** (V for subscription) |
| Nav2 fingerprint updated | `a05d6a43…` (v1.3 `ba281405…`); full diff = `pointcloud_to_laserscan` angle_min / angle_max only | **OK** (V) |
| Contact sensor output | report applied to **1** robot body (`chassis_link`, the only non-wheel rigid body); **census: objects with a collider 0 / 1097**; no contact event yet (robot standing still) | **ABNORMAL** |

## Contact sensor: why stopped

- A census of 0 / 1097 would mean the robot can drive through every object, which contradicts the STUCK and blocked episodes seen so far.
- Most likely a defect in the census code (inference, not verified): it walks `Usd.PrimRange(prim)`, which does not enter
  instance proxies; the Office assets are instanceable, so colliders inside instances are not seen. The contact report itself
  is applied per robot body and does not depend on the census.
- Whether contact **events** work is untested: the robot has not moved since the restart.
- Per the round-5 rule ("任一項不正常:停下來回報,不要自行調整"), nothing was changed and step 3 (E1 / E2) was **not started**.

Possible fixes (not done): census with `Usd.PrimRange(prim, Usd.TraverseInstanceProxies())` — needs another simulator
restart; or keep the running simulator and test events with one deliberate contact, treating the census as unavailable.

# Round 6: second restart and checks a–d (user approval 2026-12-14 round 6, item 1 (a); one restart only)

Before: collider census fixed to traverse instance proxies (dd03fc9). Offline check on the public `office.usd` and
4 of its props: each prop's collider is on the mesh inside the instance prototype; plain traversal found 0/12, instance
proxies 12/12. No other user, runner or ROS client (only the Nav2 nodes; no SSH session). Running parameters exported
(fingerprint `a05d6a43…`, 22 nodes; the first export attempt found 0 nodes in discovery and was repeated).
Sequence (Taiwan time): Nav2 stopped 21:32:17, simulator stopped 21:32:21, simulator started with `--contacts` 21:32:24,
Nav2 (v1.4 launch) started 21:32:47, all managed nodes active by 21:33. Start commands: unchanged from the round 5 block
above. Model service untouched (`qwen4-vllm` up 29 h).

| Check | Result | |
|---|---|---|
| a. `/carter1/scan` 360° | −3.1416..3.1416, 723 beams, 359.9° | OK (V) |
| a. rear body returns | rear < 0.5 m: 0 in each of 10 scans; nearest rear 1.99 m, front 1.86 m | OK (V) |
| a. AMCL / costmaps / collision_monitor | all four subscribe to `/carter1/scan`; AMCL `createLaserObject`, initial pose set; no warnings except docking_server | OK (V) |
| a. fingerprint | `a05d6a43…` (unchanged) | OK (V) |
| b. collider census | **1093 / 1097 with a collider**; without: 4 doors (`SK_Elevator_doors_outside`, `SK_Elevator_doors_inside`, `SK_DoorsOutside_Floor1`, `SK_DoorsOutside_Floor2`) | OK (V) |
| b. formal-task objects | sofa 14/14, reception desk 25/25, information desk 2/2, water cooler 2/2, plant 17/17, barrier 16/16, table 64/64; N/K answers `SM_Sofa6_328`, `SM_Sofa7_329`, `SM_Plant10`, `SM_Plant7_463`, `SM_Plant8` all with collider | OK (V) |
| c. deliberate contact | wall `SM_Wall_6m44`, 0.1 m/s straight on `/carter1/cmd_vel` from a 0.40 m front gap: **2 `found` events** at sim 87.65 s, bodies **`wheel_left` and `wheel_right`**, other `…/SM_Wall_6m44/SM_Wall_6m/SM_Wall_6m`; footprint clearance at the event **−0.008 m** to the wall (also the minimum over all objects); at rest after stopping −0.012 m | OK (V), see notes |
| d. rear marking, scan layer | plant `SM_Plant12`, base_link 1.30 m from its box (rear footprint edge 0.69 m backing; front edge 1.16 m facing). Backing: 49 scan beams end in the plant box at ±180°; voxel layer (`/carter1/scan` only) marks 22 columns in the box. Facing: 43 beams at −12.5..8.9°, 22 columns | OK (V): rear = front |
| d. rear marking, local costmap (master) | lethal cells in the plant box: **30 in both orientations, all at static-map cells; 0 from the scan** | **ABNORMAL**, see below |

Notes
- c: the contact report is applied to `chassis_link` only, yet the events name the wheels (the drive wheels are the
  front-most part; footprint x_max 0.14 m). Wheel–floor contacts produce no events. Whether a contact of the chassis
  shell itself is reported was not tested.
- b: `objects.json` has 1100 entries, the census 1097 keys: 3 ids occur twice (`SM_PaperCase_door_L`, `_R`,
  `SK_Elevator_doors_outside`), and the census keys by id.

## d: why stopped

Across the whole 6 m × 6 m local window (robot at the plant pose): the voxel layer has 136 marked columns, 12 of them
not within 0.1 m of an occupied static-map cell; the master local costmap has 395 lethal cells and **0** off the static
map (`checks_r6/overwrite_check.py`). So in the local costmap that the controller uses, scan marks of objects that are
not in the static map do not appear, behind or in front.

Likely cause (inference from the running parameters, Nav2 source behaviour not re-read): the local costmap lists
`static_map_layer` **last** (after the three scan layers and inflation) with `use_maximum: False`; in a rolling window
the static layer writes its values over the master grid, so free static cells erase scan marks. This configuration is
the same in v1.3 (pre-existing, all earlier rounds), not caused by the restart; R1 itself works at the layer level.
Collision_monitor reads the scan directly and is not affected. The global costmap (static, obstacle, inflation) is a
different order and was not checked here.

Per the rule ("任一項不正常:停下來回報,不要自行調整參數") nothing was changed and **E1 / E2 were not started**.
