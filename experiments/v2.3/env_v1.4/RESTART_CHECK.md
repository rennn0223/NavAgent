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
  instance proxies; the Office assets are instanceable, so colliders inside instances are not seen. The same could hide
  colliders from nothing else — the contact report itself is per robot body and does not depend on the census.
- Whether contact **events** work is untested: the robot has not moved since the restart.
- Per the round-5 rule ("任一項不正常:停下來回報,不要自行調整"), nothing was changed and step 3 (E1 / E2) was **not started**.

Possible fixes (not done): census with `Usd.PrimRange(prim, Usd.TraverseInstanceProxies())` — needs another simulator
restart; or keep the running simulator and test events with one deliberate contact, treating the census as unavailable.
