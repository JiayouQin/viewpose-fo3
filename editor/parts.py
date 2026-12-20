import math
def valid_pose(v,node=False):
 return len(v)==6 and all(math.isfinite(x) and abs(x)<=(32 if i<3 and not node else 3.4028234663852886e38) for i,x in enumerate(v))

# Stable node numbers stored with each action. Keep this order.
from project import PROFILE
parts=PROFILE['model_nodes'].copy()
for side,ch in [('Left','L'),('Right','R')]:
 for title,bone in [('hand','Hand'),('forearm','Forearm'),('upper arm','UpperArm'),('shoulder','Clavicle'),('twist','ForeTwist')]:
  parts[side+' '+title]='Bip01 '+ch+' '+bone
 for j,title in enumerate(('Thumb','Index','Middle','Ring','Little')):
  for k,tail in enumerate(('','1','2')):
   parts[ch+' '+title+' '+str(k+1)]='Bip01 '+ch+' '+('Finger'+str(j) if j else 'Thumb1')+tail
  if j:parts[ch+' palm '+str(j)]='Bip01 '+ch+' Hand0'+str(j)
parts.update(PROFILE.get('extra_nodes',{}))
labels=list(parts)
names=[v.encode() for v in parts.values()]
def blank():return [[0.,0,0,0,0,0,0],[1.,0,0,0,0,0,0]]
def time_text(t):
 short='%.12g'%t
 return short if float(short)==t else repr(float(t))
def encode(tracks):
 entries=['RailNodes2' if any(i<0 and len(a)>2 for i,a in tracks.items()) else 'RailNodes1']
 for i,ks in sorted(tracks.items()):
  if i and len(ks)>2:
   entries.append(str(i)+' '+str(len(ks)))
   entries.extend(' '.join([time_text(k[0])]+['%.12g'%v for v in k[1:]]) for k in ks)
 return '\n'.join(entries+['0 0',''])
def decode(path):
 tracks={}
 if not path.exists():return tracks
 f=iter(path.read_text().splitlines())
 if next(f) not in ('RailNodes1','RailNodes2'):raise ValueError('Node file version')
 for line in f:
  i,n=map(int,line.split())
  if not i:break
  assert 0<abs(i)<len(labels) and 2<=n<=32
  a=[list(map(float,next(f).split())) for j in range(n)]
  assert a[0][0]==0 and a[-1][0]==1 and all(len(k)==7 and valid_pose(k[1:],True) for k in a) and all(x[0]<y[0] for x,y in zip(a,a[1:]))
  tracks[i]=a
 return tracks

magazine_id = labels.index('Magazine') if 'Magazine' in labels else None
