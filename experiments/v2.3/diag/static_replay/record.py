"""Step 1 recorder (pre-restart): teleport carter1 to fixed points on two v2.2 routes, save raw 360 deg clouds."""
import json, glob, math, sys, time
from pathlib import Path
import numpy as np, rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import PointCloud2
from sensor_msgs_py import point_cloud2 as pc2
S = Path(__import__('os').environ['NAVAGENT_SCRATCH']); IO = S / 'io'; OUT = S / 'replay'
ROOT = Path.home() / 'NavAgent'
def route(task, cell='L4_rep1_S0'):
    f = sorted(glob.glob(str(ROOT / f'experiments/nav2_agent/runs/v22/{cell}/*/{task}_t*.jsonl')))[0]
    for l in open(f):
        e = json.loads(l)
        if e['event'] == 'samples':
            pts = [(s['x'], s['y']) for s in e['samples'] if s['x'] is not None]
    d = [0.0]
    for a, b in zip(pts, pts[1:]): d.append(d[-1] + math.dist(a, b))
    out = []
    for k in np.arange(1.0, min(d[-1], 9.0), 1.0):
        i = int(np.searchsorted(d, k)); j0 = int(np.searchsorted(d, k - 0.4)); j1 = min(int(np.searchsorted(d, k + 0.4)), len(pts) - 1)
        h = math.atan2(pts[j1][1] - pts[j0][1], pts[j1][0] - pts[j0][0])
        out.append({'s': float(k), 'x': pts[i][0], 'y': pts[i][1], 'yaw': h})
    return f, out
rclpy.init(); n = Node('replay_recorder_ro'); buf = []
n.create_subscription(PointCloud2, '/carter1/front_3d_lidar/lidar_points', lambda m: buf.append(m), qos_profile_sensor_data)
seq = int(time.time()); rec = {}
for task in ('info-desk', 'sofa-from-c2'):
    src, poses = route(task); rec[task] = {'source': str(Path(src).relative_to(ROOT)), 'poses': []}
    for p in poses:
        seq += 1
        (IO / 'reset.tmp').write_text(json.dumps({'seq': seq, 'x': p['x'], 'y': p['y'], 'yaw_deg': math.degrees(p['yaw'])}))
        (IO / 'reset.tmp').replace(IO / 'reset.json')
        t0 = time.time()
        while time.time() - t0 < 30:
            try:
                if json.loads((IO / 'reset_done.json').read_text()).get('seq') == seq: break
            except Exception: pass
            time.sleep(0.1)
        t1 = time.time()
        while time.time() - t1 < 2.0: rclpy.spin_once(n, timeout_sec=0.05)
        buf.clear()
        while len(buf) < 3: rclpy.spin_once(n, timeout_sec=0.1)
        gt = json.loads((IO / 'gt_pose.json').read_text())
        name = f"{task}_{int(p['s'])}"
        clouds = [pc2.read_points_numpy(m, field_names=('x', 'y', 'z'), skip_nans=True).astype(np.float32) for m in buf[:3]]
        np.savez_compressed(OUT / f'{name}.npz', *clouds)
        rec[task]['poses'].append({**p, 'name': name, 'gt': gt, 'frame': buf[0].header.frame_id, 'n_points': [len(c) for c in clouds]})
        print(name, round(gt['x'], 2), round(gt['y'], 2), round(math.degrees(gt['yaw'])), [len(c) for c in clouds], flush=True)
json.dump(rec, open(OUT / 'poses.json', 'w'), indent=1)
