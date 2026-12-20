def read(path):
 if not path.exists():return {}
 rows=path.read_text().splitlines()
 tag,count=rows[0].split()
 if tag!='Spike1' or not 0<=int(count)==len(rows)-1<=128:raise ValueError('Invalid Spike visibility file')
 keys={}
 for row in rows[1:]:
  x,mode=row.split();x=float(x);mode=int(mode)
  if not 0<=x<=1 or mode not in (0,1,2) or x in keys:raise ValueError('Invalid visibility key')
  keys[x]=mode
 return keys

def encode(keys):
 return (f'Spike1 {len(keys)}\n'+''.join(f'{x:.17g} {keys[x]}\n' for x in sorted(keys))).encode()

def at(keys,t):
 return keys.get(max((x for x in keys if x<=t),default=None),0)
