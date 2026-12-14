"""Round 6 check d follow-up: local-costmap master lethal cells vs voxel-layer marks, each counted when not within
0.1 m of an occupied static-map cell (truth pose for the robot frame; evaluation only)."""
import sys, time, math, json, os
ROOT = os.path.expanduser('~/NavAgent')
sys.path[:0]=[ROOT + '',ROOT + '/experiments/nav2_agent',ROOT + '/experiments/v2.3/env_v1.4']
from navagent.ros_backend import RosNav
import post_restart_checks as P
from nav2_msgs.msg import VoxelGrid
nav=RosNav(); vg={}
nav.node.create_subscription(VoxelGrid,'/carter1/local_costmap/voxel_grid',lambda m:vg.__setitem__('m',m),1)
nav.wait_ready(60); time.sleep(4)
g=json.load(open(os.environ['NAVAGENT_SCRATCH'] + '/io/gt_pose.json'))
c,s=math.cos(g['yaw']),math.sin(g['yaw'])
W=lambda px,py:(g['x']+px*c-py*s, g['y']+px*s+py*c)
G=nav.grid
def static_near(wx,wy,m=0.1):
    i=int((wx-G.ox)/G.res); j=int((wy-G.oy)/G.res); r=int(m/G.res)+1
    return any(G.data[(j+b)*G.w+(i+a)]>=65 for a in range(-r,r+1) for b in range(-r,r+1))
cells,_=P._local_cells(nav); vox=P._voxel_cols(nav,vg['m'])
print('master lethal',len(cells),'not near static',sum(not static_near(*W(*p)) for p in cells), flush=True)
print('voxel marked',len(vox),'not near static',sum(not static_near(*W(*p)) for p in vox), flush=True)
os._exit(0)
