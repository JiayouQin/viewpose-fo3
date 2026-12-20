from interpolation import nearest_zxy
import numpy as np
from scipy.spatial.transform import Rotation
from parts import names
def family(selection):
 if 0 in selection:return [0],[]
 from viewport import layout
 parents=layout()
 def ancestors(i):
  n=parents[names[i]]
  while n:
   yield n
   n=parents[n]
 chosen={names[i] for i in selection}
 roots=[i for i in selection if chosen.isdisjoint(ancestors(i))]
 lit=[i for i in range(1,len(names)) if i in selection or not chosen.isdisjoint(ancestors(i))]
 return roots,lit
def matrix(vals):
 m=np.eye(4)
 m[:3,3]=vals[:3]
 m[:3,:3]=Rotation.from_euler('ZXY',vals[3:],degrees=True).as_matrix()
 return m
class Group:
 """Apply one rigid motion around the active pivot, expressed locally per root."""
 def __init__(self,active,poses,bones,pin=False):
  self.pin=pin
  self.previous={i:np.array(v[3:]) for i,v in poses.items()}
  self.active=active
  self.base={i:bones[names[i]]@np.linalg.inv(matrix(v)) for i,v in poses.items()}
  self.world={i:bones[names[i]].copy() for i in poses}
  self.inv=np.linalg.inv(self.world[active])
 def solve(self,values):
  delta=self.base[self.active]@matrix(values)@self.inv
  result={self.active:list(values)}
  for i,base in self.base.items():
   if i==self.active:continue
   local=np.linalg.solve(delta@base,self.world[i]) if self.pin and i==1 else np.linalg.solve(base,delta@self.world[i])
   angles=Rotation.from_matrix(local[:3,:3]).as_euler('ZXY',degrees=True)
   angles=nearest_zxy(angles,self.previous[i])
   if not np.isfinite(local).all():return None
   result[i]=np.round(np.r_[local[:3,3],angles],6).tolist()
  for i,vals in result.items():self.previous[i]=np.array(vals[3:])
  return result
