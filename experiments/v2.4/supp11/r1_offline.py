"""Round 18 part 1 item 1 (事後 offline search, no driving): R1 starts whose nearest reception desk (truth box) is
1.15-2.0 m away (outside the 1.0 m success radius), static map + keepout clear (0.45 m) with cost 0; the first find result
from there and its P2 approach pose / path length (static costmap; scan marks not included, so inference only).
    /usr/bin/python3 experiments/v2.4/supp11/r1_offline.py OBJECTS_JSON OUT_JSON
"""
import json,math,sys,types
sys.path[:0]=[".","experiments/nav2_agent","experiments/v2.3/diag","experiments/v2.4/supp"]
import supp_offline as SO
from navagent import goals as G
from navagent.goals import GoalValidator, GoalError
from navagent.memory import MemoryObject, SemanticMemory
from navagent.labels import STRUCTURE
from memory_versions import floor_filter
io=sys.argv[1]
d=json.load(open(io))
T=[MemoryObject(o["id"],o["label"],tuple(o["box"]),"truth") for o in d["objects"]]
rd=[o for o in T if o.label=="reception desk"]
keep,_=floor_filter("v2.1")
mem=SemanticMemory.from_sim_dump(__import__("pathlib").Path(io),exclude_labels=STRUCTURE,include=keep)
grid,cm=SO.costmap()
v2=GoalValidator(grid,costmap_fn=lambda:cm,sort="path-binned")
out=[]
for i in range(-30,31):
  for j in range(-30,31):
    x=-4.0+0.1*i; y=3.4+0.1*j
    dn=min(o.dist(x,y) for o in rd)
    if not (1.15<=dn<=2.0): continue
    if not grid.is_clear(x,y,0.45) or G.cost_at(cm,x,y)!=0: continue
    sh,ids=SO.shown(mem,{"label":"reception desk"},(x,y))
    if not ids: continue
    o=mem.get(ids[0])
    try:
      q=v2.approach(o,(x,y)); L=G.path_lengths(cm,(x,y),[(q.x,q.y)])[0]
    except GoalError as e: q=None; L=None
    out.append({"x":round(x,1),"y":round(y,1),"near_dist":round(dn,2),"first":ids[0],"p2":None if q is None else [round(q.x,2),round(q.y,2)],"path_m":None if L is None else round(L,2),"d_orig":round(math.hypot(x+4.0,y-3.4),2)})
out.sort(key=lambda r:r["d_orig"])
json.dump(out,open(sys.argv[2],"w"))
print(len(out))
for r in out[:15]: print(r)
