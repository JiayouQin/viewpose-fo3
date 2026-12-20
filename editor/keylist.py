"""Inspect exact authored times without snapping across nearby channels."""
import tkinter as tk
import copy,attachment
from parts import labels

def index(tracks):
 result={}
 for channel,ks in sorted(tracks.items(),key=lambda p:(abs(p[0]),p[0])):
  for k in ks[1:-1]:result.setdefault(k[0],[]).append(channel)
 return dict(sorted(result.items()))

def inspect(s):
 if not s.apply():return
 s.playing=s.paused=False
 s.release();s.align()
 win=tk.Toplevel(s.root);win.title('All keys  /  '+s.action)
 win.configure(bg=s.bg);win.transient(s.root);win.grab_set()
 s.label(win,'All keys   /   '+s.action,s.mint,14,pady=10)
 s.label(win,'Choose an exact time, then select one or more tracks. Ctrl or Shift selects multiple rows.',s.dim,10,padx=14)
 body=s.frame(win,fill='both',expand=True,padx=12,pady=10)
 def box(width):
  area=s.frame(body,side='left',expand=True,fill='both',padx=4)
  scroll=tk.Scrollbar(area);scroll.pack(side='right',fill='y')
  w=tk.Listbox(area,width=width,height=16,font=('DejaVu Sans Mono',10),exportselection=False,
   bg=s.panel,fg=s.fg,selectbackground=s.mint,selectforeground=s.bg,relief='flat',activestyle='none',yscrollcommand=scroll.set)
  scroll.config(command=w.yview);w.pack(fill='both',expand=True)
  return w
 times=box(24);rows=box(55);rows.config(selectmode='extended')
 note=s.label(win,'',s.gold,10,pady=5)
 data={}
 def show(e=None):
  if not times.curselection():return
  x=list(data)[times.curselection()[0]]
  s.t=x;s.sel=next((j for j,k in enumerate(s.keys) if k[0]==x),-1)
  s.refresh()
  rows.delete(0,'end')
  for i in data[x]:
   if isinstance(i,tuple):
    if i[0]=='visibility':
     node=i[1]
     rows.insert('end',labels[node]+'   /   '+s.visnames[s.visibility_tracks()[node][x]]);continue
    child=i[1];p=s.links[child][x][0]
    rows.insert('end',labels[child]+('  →  '+labels[p] if p else '  /  Detach'));continue
   if i=='pose':
    rows.insert('end',f'Pose   /   {len(s.stamps[x][1])} nodes');continue
   k=next(k for k in s.tracks[i] if k[0]==x)
   tag='XYZ' if i<0 else 'Rot' if i else 'Rig'
   vals=k[1:4] if i<=0 else k[4:]
   rows.insert('end',f'{labels[abs(i)]:16} {tag}   '+' '.join(f'{v:9.3f}' for v in vals))
  note.config(text=f'{len(data[x])} keys at {x*100:.7f}%   /   {x*s.dur[0]:.3f} ms')
 def reload():
  all_times=index(s.tracks)
  for x in s.stamps:all_times.setdefault(x,[]).append('pose')
  for i,keys in s.visibility_tracks().items():
   for x in keys:all_times.setdefault(x,[]).append(('visibility',i))
  for i,keys in s.links.items():
   for x in keys:all_times.setdefault(x,[]).append(('link',i))
  data.clear();data.update(sorted(all_times.items()))
  times.delete(0,'end');rows.delete(0,'end')
  for x,ids in data.items():times.insert('end',f'{x*100:11.7f}%   {len(ids):3} keys')
  if not data:note.config(text='No interior keys');return
  j=min(range(len(data)),key=lambda j:abs(list(data)[j]-s.t))
  times.selection_set(j);times.see(j);show()
 def delete():
  if not rows.curselection() or not times.curselection():
   note.config(text='Select the tracks to delete first');return
  x=list(data)[times.curselection()[0]]
  ids=[data[x][j] for j in rows.curselection()]
  trial=copy.deepcopy(s.links)
  for i in ids:
   if isinstance(i,tuple) and i[0]=='link':del trial[i[1]][x]
  try:attachment.validate(trial)
  except ValueError as err:note.config(text=str(err));return
  s.snapshot();s.links=trial
  for i in ids:
   if isinstance(i,tuple):
    if i[0]=='visibility':del s.visibility_tracks()[i[1]][x]
    continue
   if i=='pose':del s.stamps[x]
   else:s.tracks[i][:]=[k for k in s.tracks[i] if k[0]!=x]
  s.rebuild();s.align();reload()
  note.config(text=f'Deleted {len(ids)} keys at {100*x:.7f}%   /   Undo to restore')
 def undo():
  s.undo();reload()
 def jump():
  if not rows.curselection():return
  x=list(data)[times.curselection()[0]]
  i=data[x][rows.curselection()[0]]
  win.destroy()
  if i=='pose':
   i=s.part if s.part in s.stamps[x][1] else next(iter(s.stamps[x][1]))
  if isinstance(i,tuple):i=i[1]
  s.raw_mode=i<0;s.tool.set('Move' if i<0 else 'Rotate')
  s.setselection([abs(i)]);s.t=x;s.align();s.tree.see(abs(i))
 bar=s.frame(win,pady=10)
 s.button(bar,'Select all at time',lambda:rows.selection_set(0,'end'))
 s.button(bar,'Delete selected',delete)
 s.button(bar,'Undo',undo)
 s.button(bar,'Go to key',jump,True)
 s.button(bar,'Close',win.destroy)
 times.bind('<<ListboxSelect>>',show)
 rows.bind('<Double-Button-1>',lambda e:jump())
 win.bind('<Escape>',lambda e:win.destroy())
 reload()
 return win,times,rows,delete,undo
