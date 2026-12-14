"""Step 1 (post-hoc, offline): AMCL likelihood-field scan matching of recorded static clouds,
front 180 deg vs 360 deg x current map vs map + unmapped objects. Grid search around truth."""
import json, math, sys
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt
ROOT = Path.home() / 'NavAgent'; sys.path.insert(0, str(ROOT / 'experiments/nav2_agent'))
from memory_versions import floor_filter
D = Path(__import__('os').environ['NAVAGENT_SCRATCH']) / 'replay'; S = D.parent
RES, OX, OY = 0.05, -29.975, -39.975
img = np.array(Image.open(ROOT / 'navagent/config/maps/office_v1.3.png').convert('L'))[::-1]   # row 0 = y origin
occ = (255 - img) / 255.0 > 0.65
H, W = occ.shape
# unmapped objects: floor objects in the scan height band (floor 0.126-2.026 m) whose box perimeter is < 30 % occupied
keep, _ = floor_filter('v2.1')
objs = [o for o in json.load(open(S / 'io/objects.json'))['objects'] if keep(o) and o['z'][0] < 2.0 and o['z'][1] > 0.13]
def cells(b):
    i0, i1 = int((b[0] - OX) / RES), int((b[2] - OX) / RES); j0, j1 = int((b[1] - OY) / RES), int((b[3] - OY) / RES)
    return max(i0, 0), min(i1, W - 1), max(j0, 0), min(j1, H - 1)
occ2 = occ.copy(); added = []
for o in objs:
    i0, i1, j0, j1 = cells(o['box'])
    if i1 < i0 or j1 < j0: continue
    per = np.concatenate([occ[j0, i0:i1 + 1], occ[j1, i0:i1 + 1], occ[j0:j1 + 1, i0], occ[j0:j1 + 1, i1]])
    if per.mean() < 0.3:
        occ2[j0:j1 + 1, i0:i1 + 1] = True; added.append(o['label'])
def field(o): return np.minimum(distance_transform_edt(~o) * RES, 2.0)   # laser_likelihood_max_dist 2.0
FIELDS = {'map': field(occ), 'map+objects': field(occ2)}
SIG, ZH, ZR, RMAX, MAXB = 0.2, 0.5, 0.5, 100.0, 360
def to_scan(pts, amin, amax, inc=0.0087):
    z = pts[:, 2]; r = np.hypot(pts[:, 0], pts[:, 1]); a = np.arctan2(pts[:, 1], pts[:, 0])
    m = (z >= -0.4) & (z <= 1.5) & (r >= 0.05) & (r <= 100) & (a >= amin) & (a <= amax)
    n = int(math.ceil((amax - amin) / inc)) + 1; rng = np.full(n, np.inf)
    np.minimum.at(rng, ((a[m] - amin) / inc).astype(int), r[m])
    return amin + np.arange(n) * inc, rng
def beams(ang, rng):
    step = max(int((len(rng) - 1) / (MAXB - 1)), 1); idx = np.arange(0, len(rng), step)
    a, r = ang[idx], rng[idx]; ok = np.isfinite(r) & (r < RMAX)
    return a[ok], r[ok]
DXY = np.arange(-0.8, 0.8001, 0.025); DYAW = np.radians(np.arange(-5, 5.01, 0.5))
def match(f, gx, gy, gyaw, a, r):
    best = None; W_ = []
    for dth in DYAW:
        th = gyaw + dth
        lx, ly = gx - 0.232 * math.cos(th), gy - 0.232 * math.sin(th)
        ex = lx + r * np.cos(th + a); ey = ly + r * np.sin(th + a)
        X = ex[None, None, :] + DXY[:, None, None]; Y = ey[None, None, :] + DXY[None, :, None]
        i = np.clip(((X - OX) / RES).astype(int), 0, W - 1); j = np.clip(((Y - OY) / RES).astype(int), 0, H - 1)
        d = f[j, i]; pz = ZH * np.exp(-d * d / (2 * SIG * SIG)) + ZR / RMAX
        w = (pz ** 3).sum(-1)          # [dx, dy]
        W_.append(w)
    W_ = np.stack(W_)                  # [yaw, dx, dy]
    k = np.unravel_index(np.argmax(W_), W_.shape)
    P = W_ / W_.sum(); Pxy = P.sum(0)
    mx = (Pxy.sum(1) * DXY).sum(); my = (Pxy.sum(0) * DXY).sum()
    Wm = W_.max(0); c = len(DXY) // 2; ch, sh = math.cos(gyaw), math.sin(gyaw)
    def at(al, cr):   # max over yaw, at truth + (along, cross)
        dx, dy = al * ch - cr * sh, al * sh + cr * ch
        return Wm[c + int(round(dx / 0.025)), c + int(round(dy / 0.025))] / Wm[c, c]
    prof = {f'{k}{v}': round(float(np.mean([at(*((s * v, 0) if k == 'al' else (0, s * v))) for s in (1, -1)])), 3)
            for k in ('al', 'cr') for v in (0.2, 0.4, 0.8)}
    return DXY[k[1]], DXY[k[2]], math.degrees(DYAW[k[0]]), mx, my, prof
poses = json.load(open(D / 'poses.json')); out = {'added_objects': sorted(set(added)), 'n_added': len(added), 'rows': []}
for task, rec in poses.items():
    for p in rec['poses']:
        clouds = np.load(D / f"{p['name']}.npz"); g = p['gt']; h = g['yaw']
        for sector, (amin, amax) in {'180': (-1.5708, 1.5708), '360': (-math.pi, math.pi)}.items():
            for mname, f in FIELDS.items():
                res = []
                for c in clouds.files:
                    a, r = beams(*to_scan(clouds[c], amin, amax))
                    bx, by, byaw, mx, my, prof = match(f, g['x'], g['y'], h, a, r)
                    res.append((bx * math.cos(h) + by * math.sin(h), -bx * math.sin(h) + by * math.cos(h), byaw,
                                mx * math.cos(h) + my * math.sin(h), -mx * math.sin(h) + my * math.cos(h), len(r), *prof.values()))
                    keys = list(prof)
                m = np.median(np.array(res), 0)
                out['rows'].append({'task': task, 's_m': p['s'], 'sector': sector, 'map': mname,
                                    'along_m': round(m[0], 3), 'cross_m': round(m[1], 3), 'yaw_deg': round(m[2], 2),
                                    'mean_along_m': round(m[3], 3), 'mean_cross_m': round(m[4], 3), 'beams': int(m[5]), 'rel_weight_at_offset': dict(zip(keys, [round(v, 3) for v in m[6:]]))})
        print(task, p['s'], [(r['sector'], r['map'], r['along_m'], r['cross_m'], r['yaw_deg']) for r in out['rows'][-4:]], flush=True)
json.dump(out, open(D / 'match.json', 'w'), indent=1)
print('added', len(added), sorted(set(added)))
