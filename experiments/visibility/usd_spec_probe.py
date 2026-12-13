import json, sys
from pxr import Sdf
l = Sdf.Layer.FindOrOpen(sys.argv[1])
vis = json.load(open(sys.argv[2]))["objects"]
def spec(pid):
    s = l.GetPrimAtPath(f"/Root/{pid}")
    if s is None:
        return None
    refs = [str(r.assetPath) for r in s.referenceList.GetAddedOrExplicitItems()] + [str(r.assetPath) for r in s.payloadList.GetAddedOrExplicitItems()]
    attrs = {a.name: str(a.default)[:40] for a in s.attributes if a.name in ("visibility", "purpose")}
    kids = [c.name for c in s.nameChildren]
    return {"type": s.typeName, "active": s.active if s.HasActive() else None, "refs": refs, "attrs": attrs,
            "apiSchemas": [str(x) for x in s.GetInfo("apiSchemas").GetAddedOrExplicitItems()] if s.HasInfo("apiSchemas") else [],
            "children": kids[:6], "instanceable": s.instanceable if s.HasInstanceable() else None}
groups = {"not_rendered": [k for k, v in vis.items() if v["reason"] == "not_rendered"],
          "visible": [k for k, v in vis.items() if v["visible"]]}
out = {g: {k: spec(k) for k in ks} for g, ks in groups.items()}
json.dump(out, open(sys.argv[3], "w"), indent=1)
for g in out:
    import collections
    c = collections.Counter()
    for k, v in out[g].items():
        if v is None:
            c["no spec in office layer"] += 1; continue
        c[(v["type"], v["active"], v["attrs"].get("visibility"), len(v["refs"]) > 0, bool(v["children"]))] += 1
    print(g, len(out[g]), c.most_common(8))
for k in ["SM_WaterCooler6_304", "SM_ChairOffice_A31", "SM_TableWorkSecurity7", "SM_Sofa6_328", "SM_Plant10"]:
    for g in out:
        if k in out[g]:
            print(k, g, out[g][k])
