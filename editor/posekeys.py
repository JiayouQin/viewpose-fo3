"""Local pose edits with bounded support, separate from source curves."""
from parts import names,magazine_id
import hand_edit
import numpy as np
from multiselect import matrix
from interpolation import node_sample
from freeze import values,relative,camera_rows,rigid
from viewport import frame_pose,animation

def capture(view,ids):
 transform=np.linalg.inv(view.camera_local) if view.first else np.eye(4)
 return {i:transform@relative(view,i) for i in ids}

def camera(action,t):
 frames=animation(action)[0]
 x=90*t;j=min(89,int(x));u=x-j
 a,b=frames[b'Camera1st'][j:j+2]
 return np.linalg.solve(frames[b'Bip01 Looking'][0],rigid((1-u)*a+u*b))

def place(action,t,data,first):
 if not first:return {i:m.copy() for i,m in data.items()}
 cam=camera(action,t)
 return {i:cam@m for i,m in data.items()}

def prop_knots(s,poses,model):
 """Split only the keyed channel. Resolve local edits through the displayed parent."""
 from scipy.spatial.transform import Rotation,Slerp
 a,b=min(poses),max(poses)
 pos={k[0] for k in s.tracks.get(-magazine_id,()) if a<k[0]<b}
 rot={k[0] for k in s.tracks.get(magazine_id,()) if a<k[0]<b}
 extra=(pos|rot)-poses.keys()
 if not extra:return poses
 knots={x:np.linalg.solve(camera(s.action,x),m) for x,m in poses.items()}
 for x in extra:
  positions,offsets=s.curves.evaluate(x,names)
  rig=matrix(s.sample(x,s.tracks[0]))
  origin=animation(s.action)[0][b'Bip01 Looking'][0]
  parent=evaluate({1:model},x,s.action)
  locks={n:origin@np.linalg.solve(rig,m) for n,m in parent.items()}
  bones=frame_pose(s.action,x*90,0,offsets,positions,locks)[0]
  knots[x]=np.linalg.solve(camera(s.action,x),rig@np.linalg.solve(origin,bones[names[magazine_id]]))
 pt=sorted(pos|poses.keys());rt=sorted(rot|poses.keys())
 xyz=np.array([knots[x][:3,3] for x in pt])
 turns=Slerp(rt,Rotation.from_matrix([knots[x][:3,:3] for x in rt]))
 out=poses.copy()
 for x in extra:
  m=np.eye(4)
  m[:3,3]=[np.interp(x,pt,v) for v in xyz.T]
  m[:3,:3]=turns(x).as_matrix()
  out[x]=camera(s.action,x)@m
 return out

def compile_keys(s):
 if not s.stamps:return {}
 base={}
 origin=animation(s.action)[0][b'Bip01 Looking'][0]
 def at(x):
  if x not in base:
   pos,rot=s.curves.evaluate(x,names)
   rig=matrix(s.sample(x,s.tracks[0]))
   bones,_=frame_pose(s.action,x*90,0,rot,pos)
   base[x]={i:rig@np.linalg.solve(origin,bones[names[i]]) for i in range(1,len(names))}
  return base[x]
 # Build each node independently so a key on one finger cannot split the arm.
 result=hand_edit.Spans()
 span=5000/(30*s.dur[0])
 by_node={}
 for x,(_,targets) in sorted(s.stamps.items()):
  for i,m in targets.items():by_node.setdefault(i,{})[x]=m
 for i in sorted(by_node):
  poses=by_node[i]
  if i==magazine_id:poses=prop_knots(s,poses,result.get(1,[]))
  raw={k[0] for j in (i,-i) for k in s.tracks.get(j,())}
  times=sorted(raw|set(poses)|{0.,1.})
  for j,x in enumerate(times):
   if x not in poses:continue
   m=poses[x]
   # Clip boundaries have no outside neighbour. A repeated edge time
   # keeps the authored endpoint in Pose2 without a synthetic extra key.
   lo,hi=times[max(0,j-1)],times[min(j+1,len(times)-1)]
   # Respect raw keys between poses. Limit the return to the source clip
   # only outside the authored sequence.
   if x==min(poses):
    source=s.stamps[x][0]
    lo=max(lo,x-span,source if source<x-1e-7 else 0.)
   if x==max(poses):
    source=s.stamps[x][0]
    hi=min(hi,x+span,source if source>x+1e-7 else 1.)
   start=poses[lo] if lo in poses else at(lo)[i]
   finish=poses[hi] if hi in poses else at(hi)[i]
   kind=int(lo<x and lo in poses)
   if kind:
    start=np.linalg.solve(camera(s.action,lo),start)
    end=np.linalg.solve(camera(s.action,x),m)
   else:end=m
   result.setdefault(i,[]).append((kind,[[lo,*values(start)],[x,*values(m)],[hi,*values(finish)],[x,*values(end)]]))
 result.prepare(s.stamps,at)
 return result

def evaluate(spans,t,action):
 out={}
 cam=None
 for i,segments in spans.items():
  for kind,ks in reversed(segments):
   if t==ks[1][0]:
    out[names[i]]=matrix(ks[1][1:]);break
   if kind==1 and ks[0][0]<=t<=ks[1][0]:
    if cam is None:cam=camera(action,t)
    out[names[i]]=cam@matrix(node_sample(t,[ks[0],ks[3]]));break
   if ks[0][0]<t<ks[2][0]:
    out[names[i]]=matrix(node_sample(t,ks[:3]));break
 if isinstance(spans,hand_edit.Spans):spans.constrain(t,out)
 return out

def encode(stamps,spans,action):
 rows=['Pose2']
 for i,segments in sorted(spans.items()):
  for kind,ks in segments:
   x=ks[1][0]
   source,targets=stamps.get(x,(x,{}))
   if i not in targets:
    # The player takes the fourth timestamp from key 2. Zero marks
    # a derived sample, rebuilt from raw channels on every edit.
    ks=ks[:3]+[[0,*ks[3][1:]]]
    source=x
   rows.append(f'{i} {source:.17g} {kind} '+' '.join('%.17g'%v for k in ks for v in k))
 # The native reader stops after the camera. Old files have no IK marks.
 marks=[f'HandIK1 {x:.17g} {h} {int(pin)}' for x,(_,targets) in sorted(stamps.items())
        for h,pin in sorted(hand_edit.groups(targets).items())]
 return ('\n'.join(rows+['0']+camera_rows(action)+marks+[''])).encode()

def read(path):
 if not path.exists():return {}
 rows=iter(path.read_text().splitlines())
 if next(rows,None)!='Pose2':raise ValueError('Unknown pose file')
 out={}
 for row in rows:
  if row=='0':
   for meta in rows:
    if not meta.startswith('HandIK1 '):continue
    _,x,h,pin=meta.split()
    x,h=float(x),int(h)
    if x not in out or h not in hand_edit.CHAINS or pin not in ('0','1'):
     raise ValueError('Invalid hand IK key')
    source,data=out[x]
    out[x]=(source,hand_edit.Targets(data,{**hand_edit.groups(data),h:pin=='1'}))
   return out
  i,source,kind,*v=row.split()
  i=int(i);ks=np.array(v,float).reshape(4,7)
  a,x,b=ks[:3,0]
  if not (0<i<len(names) and 0<=a<b<=1 and (a<x or a==x==0)
          and (x<b or x==b==1) and np.isfinite(ks).all()):raise ValueError('Invalid pose')
  if i==magazine_id and kind=="1" and x!=0 and ks[3,0]==0:continue
  # Import the editable endpoint only. Old held intervals must never mask ordinary keys.
  out.setdefault(float(x),(float(source),{}))[1][i]=matrix(ks[1,1:])
 raise ValueError('Incomplete pose file')

def adjusted(original,i,vals,ids):
 delta=matrix(vals)@np.linalg.inv(original[i])
 return {j:delta@m for j,m in original.items() if j in ids}
