from bisect import bisect_left
import warnings
import numpy as np
from scipy.spatial.transform import Rotation

def segment(a,b):
 q,r=Rotation.from_euler('ZXY',[a,b],degrees=True).as_quat()
 dot=q@r
 if dot<0:r=-r
 return q,r,np.arccos(min(1.,abs(dot)))

def node_sample(x,keys):
 j=next(i for i in range(1,len(keys)) if x<=keys[i][0])
 return between(x,keys[j-1],keys[j],None)

def between(x,a,b,arc):
 if x==a[0]:return a[1:]
 if x==b[0]:return b[1:]
 u=(x-a[0])/(b[0]-a[0])
 xyz=[l+(r-l)*u for l,r in zip(a[1:4],b[1:4])]
 if a[4:]==b[4:]:return xyz+a[4:]
 q,r,theta=arc if arc is not None else segment(a[4:],b[4:])
 v=(1-u)*q+u*r if theta<1e-5 else np.sin((1-u)*theta)*q+np.sin(u*theta)*r
 with warnings.catch_warnings():
  warnings.filterwarnings('ignore',message='Gimbal lock detected.*')
  angles=Rotation.from_quat(v).as_euler('ZXY',degrees=True)
 return xyz+nearest_zxy(angles,a[4:]).tolist()

def nearest_zxy(angles,reference):
 """Choose the equivalent ZXY rotation closest to an unwrapped edit."""
 z,x,y=angles
 ref=np.asarray(reference)
 options=np.array([[z,x,y],[z+180,180-x,y+180]],dtype=float)
 options+=360*np.rint((ref-options)/360)
 if abs(abs(x)-90)<1e-8:
  # At gimbal lock only Z+Y (+90) or Z-Y (-90) is determined.
  sign=np.sign(x)
  shift=((ref[0]-options[:,0])-sign*(ref[2]-options[:,2]))/2
  options[:,0]+=shift
  options[:,2]-=sign*shift
 return options[np.linalg.norm(options-ref,axis=1).argmin()]

class Curves:
 """Rebuild all node spans from authored keys. No sampled pose becomes a key."""
 def __init__(self,tracks):
  self.channels={}
  for i,ks in tracks.items():
   if not i or len(ks)<=2:continue
   times=[k[0] for k in ks]
   spans=[]
   for a,b in zip(ks,ks[1:]):
    if i<0:
     slope=[(v-u)/(b[0]-a[0]) for u,v in zip(a[1:4],b[1:4])]
     spans.append((a[:],b[:],slope))
    else:
     spans.append((a[:],b[:],segment(a[4:],b[4:]) if a[4:]!=b[4:] else None))
   self.channels[i]=(times,spans)
 def evaluate(self,t,names):
  positions={};offsets={}
  for i,(times,spans) in self.channels.items():
   a,b,params=spans[bisect_left(times,t,1)-1]
   if i<0:
    positions[names[-i]]=b[1:4] if t==b[0] else [v+(t-a[0])*s for v,s in zip(a[1:4],params)]
   else:offsets[names[i]]=between(t,a,b,params)
  return positions,offsets
