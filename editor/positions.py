import numpy as np
from parts import names
def parent(bones,i):
 from viewport import layout
 return bones[layout()[names[i]]]
def stock(action,i,x,offset):
 from viewport import layout,preview_pose
 from multiselect import matrix
 source=preview_pose(x)
 name=names[i]
 base=np.linalg.solve(source[layout()[name]],source[name])
 local=base@matrix(offset)
 return local[:3,3].tolist()+[0.]*3
def linear(keys,x):
 j=next(j for j in range(1,len(keys)) if keys[j][0]>=x)
 a,b=keys[j-1],keys[j]
 u=(x-a[0])/(b[0]-a[0])
 return [(1-u)*l+u*r for l,r in zip(a[1:],b[1:])]
class MoveGroup:
 def __init__(self,active,poses,bones,pin):
  self.active=active;self.poses=poses
  self.axes={i:parent(bones,i)[:3,:3].copy() for i in poses}
  self.pin=pin
 def solve(self,vals):
  delta=self.axes[self.active]@(np.array(vals[:3])-self.poses[self.active][:3])
  result={}
  for i,v in self.poses.items():
   shift=np.linalg.solve(self.axes[i],-delta if self.pin and i==1 else delta)
   result[i]=(np.array(v[:3])+shift).tolist()+[0.,0.,0.]
  return result
