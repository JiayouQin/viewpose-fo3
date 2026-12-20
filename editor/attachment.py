"""Step keys for first-person parent constraints, without changing the scene tree."""
import numpy as np
from parts import names
from functools import lru_cache

def at(keys,i,x):
 track=keys.get(i,{})
 return track.get(max((q for q in track if q<=x),default=None))

def active(keys,x):
 return {i:r for i in keys if (r:=at(keys,i,x)) and r[0]}

def offset(view,i,p):
 return np.linalg.solve(view.bones[names[p]],view.bones[names[i]])

@lru_cache(128)
def order(pairs):
 from viewport import layout
 parents=layout()
 targets={names[i]:names[p] for i,p in pairs}
 done={};path=set()
 def visit(n):
  if n is None or n in done:return
  if n in path:raise ValueError('Choose another parent to avoid a loop')
  path.add(n)
  visit(parents[n])
  if n in targets:visit(targets[n])
  path.remove(n);done[n]=parents[n]
 for n in parents:visit(n)
 return done

def validate(keys):
 for i,track in keys.items():
  if len(track)>64:raise ValueError('Maximum 64 attachment keys per part')
  if not 0<i<len(names):raise ValueError('Invalid child')
  for x,(p,m) in track.items():
   if not 0<=x<=1 or not 0<=p<len(names) or not np.isfinite(m).all():raise ValueError('Invalid attachment')
 for x in {x for track in keys.values() for x in track}:
  order(tuple((i,p) for i,(p,m) in active(keys,x).items()))

def encode(keys):
 rows=['Attach1']
 for i,track in sorted(keys.items()):
  for x,(p,m) in sorted(track.items()):
   rows.append(f'{i} {x:.17g} {p} '+' '.join('%.17g'%v for v in m[:3].flat))
 return ('\n'.join(rows+['0',''])).encode()

def read(path):
 if not path.exists():return {}
 lines=iter(path.read_text().splitlines())
 if next(lines,None)!='Attach1':raise ValueError('Invalid attachment file')
 keys={}
 for line in lines:
  if line=='0':validate(keys);return keys
  i,x,p,*data=line.split()
  m=np.eye(4);m[:3]=np.array(data,float).reshape(3,4)
  keys.setdefault(int(i),{})[float(x)]=(int(p),m)
 raise ValueError('Missing attachment terminator')
