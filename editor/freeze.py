import numpy as np
from parts import names

class Locks(dict):
 def __init__(self,*args):
  super().__init__(*args)
  self.rigs={};self.starts={}

def rig_at(locks,x,skip=()):
 for i,v in getattr(locks,'rigs',{}).items():
  if i not in skip and i in locks and locks[i][1]<=x<=locks[i][2]:return v
 return None

def release_rig(ks,x,pose):
 keep=[k for k in ks if abs(k[0]-x)>=.0009]
 if len(keep)>=32:raise ValueError('Full rig has 32 keys. Remove one before unfreezing.')
 if len(keep)<len(ks)-1:raise ValueError('Two rig keys are too close. Move the playhead slightly.')
 if max(abs(v) for v in pose[:3])>32:raise ValueError('Restore the original aimed view before unfreezing.')
 return sorted(keep+[[x]+list(pose)])

def values(m):
 from scipy.spatial.transform import Rotation
 return [*m[:3,3],*Rotation.from_matrix(m[:3,:3]).as_euler('ZXY',degrees=True)]

def release_pose(view,held):
 from multiselect import matrix
 if not view.first:return held[:6]
 # Carry the screen-space pose into the destination camera frame.
 cam=np.linalg.solve(view.origin,view.bones[b'Camera1st'])
 return values(cam@np.linalg.inv(matrix(held[6:]))@matrix(held[:6]))

from functools import lru_cache
@lru_cache(None)
def camera_rows(action):
 from viewport import animation
 data=animation(action)[0]
 inv=np.linalg.inv(data[b'Bip01 Looking'][0])
 return [' '.join('%.15g'%q for q in values(inv@rigid(m))) for m in data[b'Camera1st']]

def encode(locks,action='Reload'):
 rows=['Freeze1']
 for i,(owner,a,b,m) in sorted(locks.items()):
  rows.append(f'{i} {owner} '+' '.join('%.17g'%v for v in [a,b,*m[:3,:3].flat,*m[:3,3]]))
 rows.append('0')
 rigs=getattr(locks,'rigs',{})
 if rigs:
  rows.append(f'Rig2 {len(rigs)}')
  for owner,v in sorted(rigs.items()):rows.append(str(owner)+' '+' '.join('%.17g'%q for q in v))
  rows.extend(camera_rows(action))
  for owner,x in getattr(locks,'starts',{}).items():
   if owner in rigs:rows.append(f'Start {owner} {x:.17g}')
 return ('\n'.join(rows+[''])).encode()

def read(path):
 if not path.exists():return Locks()
 rows=iter(path.read_text().splitlines())
 if next(rows,None)!='Freeze1':raise ValueError('Unknown freeze version')
 locks=Locks()
 for row in rows:
  if row=='0':
   extra=next(rows,None)
   if extra is None:return locks
   tag,n=extra.split()
   if tag!='Rig2' or not 0<int(n)<len(names):raise ValueError('Invalid rig freeze')
   for _ in range(int(n)):
    owner,*v=next(rows).split()
    owner=int(owner);v=list(map(float,v))
    if owner not in locks or locks[owner][0]!=owner or len(v)!=12 or not np.isfinite(v).all():raise ValueError('Invalid rig pose')
    locks.rigs[owner]=v
   for line in rows:
    if line.startswith('Start '):
     _,i,x=line.split();locks.starts[int(i)]=float(x)
   return locks
  i,owner,*data=row.split()
  i,owner=int(i),int(owner)
  a,b,*values=map(float,data)
  m=np.eye(4)
  m[:3,:3]=np.reshape(values[:9],(3,3))
  m[:3,3]=values[9:]
  if not (0<i<len(names) and 0<owner<len(names) and i not in locks and 0<=a<b<=1 and len(values)==12 and np.isfinite(m).all()):raise ValueError('Invalid freeze')
  locks[i]=(owner,a,b,m)
 raise ValueError('Incomplete freeze')

def relative(view,i):
 return np.linalg.solve(view.origin,view.rig@view.bones[names[i]])

def rigid(m):
 # Linear interpolation of matrix entries can shrink the axes between frames.
 u,_,vt=np.linalg.svd(m[:3,:3])
 out=m.copy()
 out[:3,:3]=u@vt
 return out

def bake(view,action,x,ids,tracks,sample,ground,raw_parent=None):
 from viewport import frame_pose,layout
 from scipy.spatial.transform import Rotation
 from parts import blank,labels
 base,_=frame_pose(action,x*90,0,{})
 edits={}
 for i in ids:
  name=names[i]
  parent=layout()[name]
  ref=raw_parent[parent] if raw_parent is not None and i in (5,6,7,8,9) and parent not in [names[j] for j in ids] else view.bones[parent]
  local=np.linalg.solve(ref,view.bones[name])
  stock=np.linalg.solve(base[parent],base[name])
  angles=Rotation.from_matrix(np.linalg.solve(stock[:3,:3],local[:3,:3])).as_euler('ZXY',degrees=True)
  prior=sample(x,tracks.get(i,blank()))
  angles+=360*np.round((np.array(prior[3:])-angles)/360)
  for key,values in ((-i,local[:3,3].tolist()+[0.]*3),(i,prior[:3]+angles.tolist())):
   ks=tracks.get(key)
   if not ks:ks=blank() if key>0 else [[u]+ground(i,u) for u in (0.,1.)]
   keep=[k for k in ks if abs(k[0]-x)>=.0009]
   if len(keep)>=32:raise ValueError(labels[i]+' has 32 keys. Remove a key before unfreezing.')
   if len(keep)<len(ks)-1:raise ValueError('Two keys are too close. Move the playhead slightly.')
   edits[key]=sorted(keep+[[x]+values])
 return edits
