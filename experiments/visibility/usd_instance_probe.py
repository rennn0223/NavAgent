import json, sys, collections
from pxr import Sdf
off = Sdf.Layer.FindOrOpen(sys.argv[1]); nav = Sdf.Layer.FindOrOpen(sys.argv[2])
probe = json.load(open(sys.argv[3])); vis = json.load(open(sys.argv[4]))["objects"]
def attrs(l, path):
    s = l.GetPrimAtPath(path)
    return {} if s is None else {a.name: a.default for a in s.attributes}
overs = set()
nav.Traverse("/World/office", lambda p: overs.add(p.name) if p.IsPrimPath() else None)
print("NavAgent.usd overs under office:", len(overs), sorted(overs)[:10])
for g in ("not_rendered", "visible"):
    sc = collections.Counter(); z = []
    for k in probe[g]:
        a = attrs(off, f"/Root/{k}")
        s = a.get("xformOp:scale"); t = a.get("xformOp:translate")
        sc[tuple(round(x, 2) for x in s) if s is not None else None] += 1
        if t is not None: z.append(round(t[2], 1))
        if k in overs: print("  override on", g, k)
    print(g, "scales", sc.most_common(5), "z(cm?) values", collections.Counter(z).most_common(6))
# show raw attrs and gt z of non-box not_rendered
for k in [k for k in probe["not_rendered"] if vis[k]["label"] != "box"]:
    a = attrs(off, f"/Root/{k}")
    print(k, vis[k]["label"], {n: (tuple(round(x, 2) for x in v) if hasattr(v, "__len__") else v) for n, v in a.items() if n.startswith("xformOp:")})
