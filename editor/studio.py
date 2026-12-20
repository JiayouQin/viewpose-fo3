from project import configure, PROFILE
game_data,plugins,launch_options=configure()
import attachment,numpy as np
import keylist,sys,visibility
import tkinter as tk
from tkinter import messagebox
from pathlib import Path
import math,time,os,copy
base=Path(__file__).resolve().parent
action='Reload'
file=plugins/'Single.track'
item_label=PROFILE['label']
max_poses=math.inf
bg='#11181e'; panel='#1a252e'; fg='#e6edf1'; dim='#9aafb9'; mint='#75ecd0'; gold='#ffba77'
root=tk.Tk();root.tk.call("tk","scaling",1.35);root.configure(bg=bg);root.geometry('1280x800');root.minsize(1120,690)
root.title(f'ViewPose   /   {PROFILE["mesh_path"].name}   /   {PROFILE["animation_path"].name}')
def frame(parent,col=bg,**kw):
 w=tk.Frame(parent,bg=col);w.pack(**kw);return w
def label(parent,text,color=fg,size=10,**kw):
 w=tk.Label(parent,text=text,bg=parent['bg'],fg=color,font=('DejaVu Sans',size));w.pack(**kw);return w
def button(parent,text,cmd,primary=False,**kw):
 w=tk.Button(parent,text=text,command=cmd,relief='flat',bd=0,bg=mint if primary else '#30414e',fg=bg if primary else fg,activebackground=gold,activeforeground=bg,padx=12,pady=7,font=('DejaVu Sans',10,'bold'),cursor='hand2');w.pack(side='left',padx=3,**kw);return w
def entry(parent,var,width):
 return tk.Entry(parent,textvariable=var,bg='#0e171d',fg=fg,insertbackground=mint,relief='flat',width=width,justify='center',font=('DejaVu Sans Mono',11))
def load(path):
 lines=path.read_text().splitlines();_,a,b,n=lines[0].split()
 keys=[list(map(float,s.split())) for s in lines[1:]]
 return [int(a),int(b)],keys
dur,keys=load(file);sel=0;t=0.;playing=False;history=[];dirty=False;updating=False
from interpolation import node_sample,Curves,nearest_zxy
from positions import MoveGroup,stock,linear
from rotation_drag import LocalRotation,draw_pivot
raw_mode=True
def raw():
 return bool(part and raw_mode)
def trackid(i):
 return -i if i and raw_mode else i
def ground(i,x):
 return stock(action,i,x,node_sample(x,tracks.get(i,blank())))
def active(i):
 return channel_rows(trackid(i))
def channel_rows(key):
 i=abs(key)
 if key not in tracks:
  tracks[key]=[[x]+ground(i,x) for x in (0.,1.)] if key<0 else blank()
 return tracks[key]
def values_at(i,x):
 ks=active(i)
 if (i==magazine_id and renderer is not None and i in stampcurves
     and not any(k[0]==x for k in ks)
     and any(k[0]==x for k in tracks.get(-trackid(i),()))):
  # At a partial knot the other component comes from the camera curve.
  # Convert it back to local space before displaying or keying it.
  visible=posekeys.evaluate({i:stampcurves[i]},x,action).get(names[i])
  if visible is not None:
   parent,neutral,_,_=local_group_frames(x,{i},set())[i]
   if trackid(i)<0:return np.linalg.solve(parent,visible)[:3,3].tolist()+[0.]*3
   values=node_sample(x,ks)
   angles=freeze.values(np.linalg.solve(neutral,visible))[3:]
   values[3:]=nearest_zxy(angles,values[3:]).tolist()
   return values
 if trackid(i)<0:return linear(ks,x) if len(ks)>2 else ground(i,x)
 return node_sample(x,ks) if i else sample(x,ks)
def use_tool():
 global raw_mode,keys,playing,paused
 if not apply():
  tool.set('Move' if raw_mode else 'Rotate');return
 raw_mode=tool.get()=='Move'
 playing=paused=False
 release();setselection(selected);align()
def cleartrack(i):
 tracks.pop(trackid(i),None);active(i)
from parts import magazine_id,valid_pose,labels,names,blank,encode,decode
model_ids={i for i,label in enumerate(labels) if label in PROFILE['model_nodes'] or label in PROFILE.get('extra_nodes',{})}
def frame_count():
 return 30*dur[0]/1000
visibility_name=PROFILE['visibility_node']
visid=labels.index(visibility_name) if visibility_name in labels else None
def visibility_files():
 # Preserve the original visibility file for the primary node. Other
 # tracks use the same stable node IDs as the pose and attachment files.
 if visid is None:return {}
 result={visid:file.with_suffix('.visibility')}
 for label in PROFILE.get('visibility_nodes',()):
  i=labels.index(label)
  if i!=visid:result[i]=file.with_suffix(f'.visibility-{i}')
 return result
def visibility_tracks():
 if visid is None:return {}
 return {visid:viskeys,**extra_vis}
def selected_visibility():
 return next((i for i in reversed(selected) if i in visibility_tracks()),None)
def flags_in(ids):
 return [ks for i,ks in visibility_tracks().items() if i in ids]
import freeze
def sample(x,ks=None,instant=None):
 if ks is None:return values_at(part,x)
 keys=ks
 i=next(j for j in range(len(keys)-1) if keys[j+1][0]>=x)
 u=(x-keys[i][0])/(keys[i+1][0]-keys[i][0])
 def slope(a,b):return 2*a*b/(a+b) if a*b>0 else 0
 result=[]
 for j in range(1,7):
  l,a,b,h=[keys[q][j] for q in (max(0,i-1),i,i+1,min(len(keys)-1,i+2))]
  result.append(a+(b-a)*(3*u*u-2*u**3)+slope(a-l,b-a)*(u**3-2*u*u+u)+slope(b-a,h-b)*(u**3-u*u))
 return result
import posekeys
def curve_state():
 rows={i:tuple(map(tuple,ks)) for i,ks in tracks.items() if not i or len(ks)>2}
 poses={x:(source,{i:m.tobytes() for i,m in data.items()}) for x,(source,data) in stamps.items()}
 arms={x:dict(data.arms) for x,(_,data) in stamps.items() if getattr(data,'arms',None)}
 return rows,poses,action,dur[0],arms

def rebuild(force=False):
 global curves,stampcurves,committed,pending,cached_frame
 state=curve_state()
 pending=False
 if not force and state==committed:return
 curves=Curves(tracks)
 stampcurves=posekeys.compile_keys(sys.modules[__name__])
 committed=state
 cached_frame=None

def serialize():
 out=['Railway1 %d %d %d'%(dur[0],dur[1],len(tracks[0]))]
 for row in tracks[0]:
  x='%.6f'%row[0]
  out.append(' '.join([x if float(x)==row[0] else repr(float(row[0]))]+['%.6f'%v for v in row[1:]]))
 data={file:('\n'.join(out)+'\n').encode()}
 data[file.with_suffix('.nodes')]=encode(tracks).encode()
 if (locks or file.with_suffix('.freeze').exists()):
  data[file.with_suffix('.freeze')]=freeze.encode(locks,action)
 for i,path in visibility_files().items():
  flags=visibility_tracks()[i]
  if flags or path.exists():data[path]=visibility.encode(flags)
 if (stamps or file.with_suffix('.poses').exists()):
  data[file.with_suffix('.poses')]=posekeys.encode(stamps,stampcurves,action)
 if (links or file.with_suffix('.attach').exists()):
  data[file.with_suffix('.attach')]=attachment.encode(links)
 return data
def disk():
 files=[file,file.with_suffix('.nodes'),file.with_suffix('.freeze')]
 files.extend(visibility_files().values())
 files.extend([file.with_suffix('.poses'),file.with_suffix('.attach')])
 return {p:p.read_bytes() for p in files if p.exists()}
def authored_state():
 return (committed,attachment.encode(links),tuple(dur),tuple((i,tuple(sorted(ks.items()))) for i,ks in visibility_tracks().items()),
         freeze.encode(locks,action) if locks else None)
def update_saved():
 global dirty
 global pending
 pending=curve_state()!=committed
 dirty=pending or authored_state()!=saved_state
 if pending:
  badge.config(text='Preview · Add key or Save',fg=gold)
  return
 badge.config(text='●  Unsaved' if dirty else '✓  Saved',fg=gold if dirty else mint)
def readnodes():
 global links,saved_state,viskeys,extra_vis,locks,tracks,part,baseline,diskstate,loaded_path,stamps,stampcurves,curves
 extra_vis={i:visibility.read(path) for i,path in visibility_files().items()}
 viskeys=extra_vis.pop(visid,{})
 locks=freeze.read(file.with_suffix('.freeze'))
 tracks=decode(file.with_suffix('.nodes'))
 links=attachment.read(file.with_suffix('.attach'))
 tracks[0]=keys;part=0
 stamps=posekeys.read(file.with_suffix('.poses'))
 rebuild(True)
 loaded_path=file;baseline=serialize();diskstate=disk();saved_state=authored_state()
 if "setselection" in globals():setselection([0])
readnodes()
def snapshot():
 global dirty
 # Compiled spans are immutable. A pending preview depends on the
 # previous spans even when a later Add or Save has rebuilt them.
 preview=(committed,curves,stampcurves) if pending else None
 state=copy.deepcopy((dur,tracks,locks,stamps,viskeys,extra_vis,links,selected,sel,t))
 history.append((state,preview));del history[:-80];dirty=True;status.config(text='Editing '+action,fg=dim)
def restore_edit():
 global dur,tracks,locks,stamps,viskeys,extra_vis,links,sel,t,playing,paused
 global committed,curves,stampcurves,cached_frame
 state,preview=history.pop()
 dur,tracks,locks,stamps,viskeys,extra_vis,links,ids,sel,t=state
 if preview is not None:
  committed,curves,stampcurves=preview
  cached_frame=None
 setselection(ids);playing=paused=False
 return preview is not None

def undo():
 if history:
  interrupt_retime()
  release()
  if not restore_edit():rebuild()
  align();status.config(text='Edit undone',fg=mint)
def reset():
 global dur,keys,dirty
 wasdirty=dirty
 snapshot()
 if part:
  if pin_active() and len(active(1))>2:
   if not messagebox.askyesno('Reset linked tracks','Reset the Model track too? This clears all Model keys, including pinned poses. Cancel to keep the tracks unchanged.'):
    history.pop();dirty=wasdirty;return
  for i in group_ids():cleartrack(i)
  keys=active(part)
 else:dur,keys=[PROFILE['source_ms'],300],blank()
 tracks[trackid(part)]=keys;rebuild();choose(0 if part else 1)
from multiselect import family,Group
selected=[0];roots=[0];lit=[];anchor=0
def setselection(ids):
 global selected,roots,lit,part,keys
 interrupt_retime()
 selected=list(dict.fromkeys(ids)) or [0]
 roots,lit=family(selected)
 part=roots[0]
 for i in roots:active(i)
 keys=active(part)
def pickmany(ids):
 global playing,paused,anchor
 if not apply():return
 playing=paused=False;anchor=ids[0]
 setselection(ids);align()
 if len(selected)>1:
  status.config(text=f'{len(selected)} selected   /   {labels[part]} pivot   /   {len(roots)} linked tracks',fg=mint)
 else:status.config(text=labels[part]+'   /   Locked   /   Drag XYZ to edit   /   Esc to deselect',fg=mint)
def picknode(index,ctrl=False,shift=False):
 global anchor
 if not index or not part or not(ctrl or shift):pickmany([index]);return
 if shift:
  old=anchor
  ids=list(range(min(old,index),max(old,index)+1))
  pickmany(([i for i in selected if i not in ids] if ctrl else [])+ids)
  anchor=old
 elif index in selected:pickmany([i for i in selected if i!=index] or [index])
 else:pickmany(selected+[index])
def picklist(e):
 i=tree.nearest(e.y)
 if part and (not e.state&5 or i==0):lockhint();return 'break'
 picknode(i,bool(e.state&4),bool(e.state&1))
 return 'break'
def listview():
 global prevlist
 flags=visibility_tracks()
 items=tuple(('❄  ' if i in locks else '◆  ' if len(tracks.get(trackid(i),[]))>2 or (i and len(tracks.get(-trackid(i),[]))>2) or links.get(i) or flags.get(i) or (not i and stamps) or any(i in row[1] for row in stamps.values()) else '    ')+s for i,s in enumerate(labels))
 if items!=prevlist:
  tree.delete(0,'end');tree.insert('end',*items);prevlist=items
 tree.selection_clear(0,'end')
 for i in selected:tree.selection_set(i)
 tree.activate(part)
 canvas.config(cursor='crosshair' if part else 'arrow')
 clearbtn.config(state='normal' if part else 'disabled')
 limits.config(text='Raw XYZ   /   Linear' if raw() else 'Rotation offsets' if part else 'Rig position ±32   /   Free rotation')
 partlabel.config(text=labels[part]+(f'   +{len(selected)-1}' if len(selected)>1 else ''))
def pin_active():
 return pin.get() and 1 in lit and 1 not in roots
def group_ids():
 if pin_active():
  active(1)
  return roots+[1]
 return roots
def hands(which):
 global t
 ids=[labels.index(name+' hand') for name in which]
 pickmany(ids)
 tree.see(ids[0])
 if renderer:mode(False)
def matching(ks,x):
 return next((j for j,k in enumerate(ks) if k[0]==x),None)
def held(i):
 return i in locks and locks[i][1]<=t<=locks[i][2]
def frozen():
 return held(part) if part else freeze.rig_at(locks,t) is not None
def held_values():
 return freeze.values(locks[part][3]) if part else freeze.rig_at(locks,t)[:6]
def update_hold(data):
 for i,m in data.items():
  owner,a,b,_=locks[i]
  locks[i]=(owner,a,b,m)
def edit_hold(original,vals):
 if part:
  update_hold(posekeys.adjusted(original,part,vals,moving_pose_ids(pose_ids())))
 else:
  for owner,v in locks.rigs.items():
   if held(owner):locks.rigs[owner]=list(vals)+v[6:]
  affected=[i for i in original if i]
  update_hold(posekeys.adjusted(original,0,vals,affected))
def visibility_key(mode):
 global playing,paused
 target=selected_visibility()
 if target is None or not apply():return
 flags=visibility_tracks()[target]
 playing=paused=False
 if mode is None and t not in flags:return
 if mode is not None and t not in flags and len(flags)>=128:
  status.config(text='Remove a visibility key first',fg=gold);return
 snapshot()
 if mode is None:del flags[t]
 else:flags[t]=mode
 show_time(t)
 status.config(text=labels[target]+'   /   '+('Visibility key removed' if mode is None else f'{visnames[mode]} from {t*100:.4f}%')+'   /   Ctrl+S to save',fg=mint)
def visit_visibility(step):
 global playing,paused
 flags=visibility_tracks().get(selected_visibility())
 if not flags or not apply():return
 playing=paused=False
 xs=sorted(flags,reverse=step<0)
 show_time(next((x for x in xs if step*(x-t)>0),xs[0]))
clipboard_pose=None
def pose_ids():
 if not part:return list(range(1,len(names)))
 return [i for i in lit if i not in model_ids or 1 in selected or i in selected or pin_active() or part in model_ids]
def copy_pose(event=None):
 global clipboard_pose,playing,paused
 if event and isinstance(event.widget,tk.Entry):return
 if renderer is None or not apply():return
 release();playing=paused=False
 show_time(t)
 clipboard_pose=(action,t,renderer.first,posekeys.capture(renderer,pose_ids()),scope())
 status.config(text=f'Copied {len(clipboard_pose[3])} nodes at {t*100:.4f}%   /   Ctrl+V to paste',fg=mint)
 return 'break'
def put_pose(x,source,data):
 if x not in stamps and len(stamps)>=max_poses:raise ValueError('Delete a pose before adding more')
 if x in stamps:data=posekeys.hand_edit.merged(stamps[x][1],data)
 stamps[x]=(source,data)
def pose_edge(x):
 # A stance has real endpoint poses. Keep raw channel sentinel rows
 # untouched and let the pose own the visible transform at those times.
 return False
def replace_local_keys(x,ids):
 # An absolute pose owns both components at this exact time.
 if pose_edge(x):return
 for i in ids:
  for c in (-i,i):
   rows=tracks.get(c)
   if rows:rows[:]=[k for k in rows if k[0]!=x]

def paste_pose(event=None):
 global playing,paused
 if event and isinstance(event.widget,tk.Entry):return
 if not clipboard_pose or clipboard_pose[0]!=action:
  status.config(text='Copy a pose in this clip first',fg=gold);return
 if not apply():return
 _,source,first,data,copied_ids=clipboard_pose
 if not (.001<=t<=.999 or pose_edge(t)) or abs(t-source)<1e-6:
  status.config(text='Choose a different time for the copy',fg=gold);return
 # Attachments override absolute pose keys. A pasted transform on an
 # attached node therefore belongs to its parent-relative offset track.
 active_links=attachment.active(links,t)
 # A copied hand includes its fingers. Respect separately keyed links
 # at the destination unless the copy explicitly included their tracks.
 protected=(active_links.keys()-copied_ids) | independent_links(t,copied_ids)
 data={i:m for i,m in data.items() if i not in protected}
 if not data:
  status.config(text='Select the attached node to copy its offset',fg=gold);return
 held_ids={i for i in data if held(i)}
 follows={i:active_links[i][0] for i in data if i in active_links and i not in held_ids}
 free=data.keys()-held_ids-follows.keys()
 if free and t not in stamps and len(stamps)>=max_poses:
  status.config(text='Delete a pose before adding more',fg=gold);return
 if any(t not in links[i] and len(links[i])>=64 for i in follows):
  status.config(text='Maximum 64 attachment keys per part',fg=gold);return
 release();playing=paused=False
 if follows or held_ids:draw()
 current=posekeys.place(action,t,data,first)
 if first and renderer.held_rig is not None:
  current={i:renderer.camera_local@m for i,m in data.items()}
 # Retarget a copied hand to the destination shoulder. A full-rig copy
 # already contains its authored arm, so leave that pose exactly as copied.
 arm_keys={}
 if use_hand_ik() and all((h in free or h in held_ids) and h in copied_ids for h in roots) and all(
     not (posekeys.hand_edit.members(h)-{h}) & data.keys() for h in roots):
  ctx=hand_gesture(t)
  if not ctx:return
  try:solved=ctx[1].place(current)
  except ValueError as exc:
   status.config(text=str(exc),fg=gold);return
  for h in roots:
   # A reach clamp moves the copied fingers with the wrist as one unit.
   shift=solved[h]@np.linalg.inv(current[h])
   for i in set(family([h])[1]) & (free|held_ids):
    if i not in model_ids:current[i]=shift@current[i]
  for i,m in solved.items():
   if i not in data or i in roots:current[i]=m
  if frozen():held_ids.update(solved)
  else:
   free=free|solved.keys()
   arm_keys=solved.arms
 offsets={}
 for i,parent in follows.items():
  # When the parent is pasted too, use its destination transform.
  target=current[parent] if parent in current else freeze.relative(renderer,parent)
  offsets[i]=(parent,np.linalg.solve(target,current[i]))
 snapshot()
 replace_with_offsets(t,offsets)
 for i,row in offsets.items():links[i][t]=row
 if held_ids:update_hold({i:current[i] for i in held_ids})
 if free:
  replace_local_keys(t,free)
  put_pose(t,stamps[t][0] if t in stamps else source,posekeys.hand_edit.Targets({i:current[i] for i in free},arm_keys))
 if held_ids:
  refresh();status.config(text='Pasted into held pose   /   Add key to place',fg=mint)
 else:
  if free or offsets:rebuild()
  show_time(t);status.config(text=f'Pasted pose at {t*100:.4f}%   /   Ctrl+Z to undo',fg=mint)
 return 'break'
def has_pose(x):
 return x in stamps and (not part or part in stamps[x][1])
def pose_active():
 return has_pose(t)
def attached():
 r=attachment.at(links,part,t)
 return r if r and r[0] and not frozen() else None

def replace_with_offsets(x,ids,*,overwrite=False):
 # A keyed offset owns the transform only at its own diamond. Leave
 # intervening free motion, siblings and the fixed track ends alone.
 if not ids or not 0<x<1:return
 # At the start of an attachment an existing free key controls the
 # approach. Dropping it here makes the last free frame jump. Inside
 # a linked interval the underlying key cannot drive the approach.
 if not overwrite:
  prior=attachment.active(links,math.nextafter(x,0.))
  ids={i for i in ids if i in prior or (x in links.get(i,{}) and not links[i][x][0])}
  if not ids:return
 replace_local_keys(x,ids)
 if x in stamps:
  source,poses=stamps[x]
  removed=set(ids)
  for h,pin_model in posekeys.hand_edit.groups(poses).items():
   if h in ids:removed.update(posekeys.hand_edit.members(h,pin_model))
  remaining=posekeys.hand_edit.subset(poses,poses.keys()-removed)
  if remaining:stamps[x]=(source,remaining)
  else:del stamps[x]

def attach_key(detach=False):
 global playing,paused
 if not part or action=='Aim' or not renderer or not apply():return
 release();playing=paused=False
 if frozen():
  status.config(text='Place the held pose before attaching',fg=gold);return
 ids=[i for i in selected if i in attachment.active(links,t)] if detach else roots
 if not ids:return
 if detach and not .001<=t<=.999:
  status.config(text='Detach inside the clip to keep a free pose',fg=gold);return
 if detach and t not in stamps and len(stamps)>=max_poses:
  status.config(text='Delete a pose before adding more',fg=gold);return
 draw()
 p=0 if detach else labels.index(parentvar.get())
 trial=copy.deepcopy(links)
 for i in ids:
  trial.setdefault(i,{})[t]=(p,np.eye(4) if detach else attachment.offset(renderer,i,p))
 try:attachment.validate(trial)
 except ValueError as err:
  status.config(text=str(err),fg=gold);return
 snapshot()
 if detach:
  replace_local_keys(t,ids)
  put_pose(t,stamps[t][0] if t in stamps else t,{i:freeze.relative(renderer,i) for i in ids})
  rebuild()
 else:
  replace_with_offsets(t,ids)
  rebuild()
 links.clear();links.update(trial)
 show_time(t)
 status.config(text=('Detached at current pose' if detach else 'Following '+labels[p])+'   /   Ctrl+S to save',fg=mint)

def scope():
 # A diamond represents every keyed channel for these nodes. The full
 # rig also owns composite poses, but does not own unrelated local tracks.
 if not part:return {0}
 # Family roots avoid applying a transform twice. The timeline must
 # still include every explicit selection, even below another selection.
 return set(group_ids()) | set(selected) | (set(lit) if linked.get() else set())

def independent_links(x,ids):
 # Attach and Detach markers belong to their own track. An unselected
 # child's release pose must stay paired with its Detach marker.
 return {i for i,track in links.items() if i not in ids and x in track}

def pose_members(x,ids):
 if x not in stamps:return set()
 nodes=set(stamps[x][1])
 if 0 in ids:return nodes-independent_links(x,ids)
 # A pose edit carries its dependent nodes as one rigid group. Delete
 # and retime that same group without consuming a sibling's pose.
 if nodes.intersection(roots):
  group=ids | set(pose_ids())
  for h,pinned in posekeys.hand_edit.groups(stamps[x][1]).items():
   if h in group:group.update(posekeys.hand_edit.members(h,pinned))
  return (nodes & group) - independent_links(x,ids)
 return nodes & ids

def timeline_times():
 ids=scope()
 times={0.,1.}
 times.update(k[0] for i,ks in tracks.items() if abs(i) in ids for k in ks[1:-1])
 times.update(x for x in stamps if pose_members(x,ids))
 times.update(x for i in ids for x in links.get(i,{}))
 for flags in flags_in(ids):times.update(flags)
 return sorted(times)

def split_pose(x,ids):
 moving=pose_members(x,ids)
 if not moving:return None
 source,all_nodes=stamps.pop(x)
 rest=posekeys.hand_edit.subset(all_nodes,all_nodes.keys()-moving)
 if rest:stamps[x]=(source,rest)
 return source,posekeys.hand_edit.subset(all_nodes,moving)

def changed_scope():
 align()
 status.config(text='Each diamond includes XYZ, rotation, pose, visibility and links for the selected nodes',fg=mint)

def markers(span):
 # A single diamond per distinct time. Stagger near neighbours vertically
 # while retaining their exact horizontal time coordinate.
 last=[];result=[]
 for x in timeline_times():
  a=24+span*x
  row=next((j for j,b in enumerate(last) if a-b>=17),len(last))
  if row==len(last):last.append(a)
  else:last[row]=a
  result.append((x,a,40+18*row))
 return result
def hold_capacity(ids):
 active=attachment.active(links,t)
 if any(i not in active for i in ids) and t not in stamps and len(stamps)>=max_poses:
  status.config(text='Delete a pose before adding more',fg=gold);return False
 if any(i in active and t not in links[i] and len(links[i])>=64 for i in ids):
  status.config(text='Maximum 64 attachment keys per part',fg=gold);return False
 return True

def held_arms():
 return {h:held(1) and locks[1][0]==h for h in posekeys.hand_edit.CHAINS
         if all(held(i) and locks[i][0]==h for i in posekeys.hand_edit.members(h))}

def place_released(captured,start,arms):
 # Resolve the target in the destination camera, then constrain linked
 # children relative to the moving parent after the temporary hold is gone.
 active=attachment.active(links,t)
 current=posekeys.place(action,t,captured,renderer.first)
 free={i:m for i,m in current.items() if i not in active}
 if free:
  replace_local_keys(t,free)
  put_pose(t,stamps[t][0] if t in stamps else start,posekeys.hand_edit.Targets(free,arms))
 follows={i:active[i][0] for i in current if i in active}
 replace_with_offsets(t,follows)
 rebuild()
 if not follows:return
 draw()
 for i,parent in follows.items():
  target=current[parent] if parent in current else freeze.relative(renderer,parent)
  links[i][t]=(parent,np.linalg.solve(target,current[i]))

def toggle_freeze():
 global playing,paused,t,sel,keys,locks
 if not part or renderer is None or not apply():return
 release()
 owners={locks[i][0] for i in selected if i in locks}
 if owners:
  released=[i for i in locks if locks[i][0] in owners]
  visible=[i for i in released if locks[i][1]<=t<=locks[i][2]]
  old=t
  playing=paused=False
  edits={}
  if visible:
   # Legacy clips reserve endpoints for the default rig.
   if not pose_edge(t):t=max(.001,min(.999,t))
   if t!=old:
    draw()
    if any(names[i] not in renderer.locks for i in visible):
     t=old;align();status.config(text='Choose a frame inside the freeze interval',fg=gold);return
   if not hold_capacity(visible):
    t=old;align();return
   # Read the actual held pose before releasing the rig or camera.
   edits=posekeys.capture(renderer,visible)
  start=max([max(locks[i][1],getattr(locks,'starts',{}).get(locks[i][0],locks[i][1])) for i in visible],default=t)
  arms=held_arms()
  x=t;t=old
  snapshot()
  t=x
  for i in released:del locks[i]
  for owner in owners:getattr(locks,"rigs",{}).pop(owner,None)
  for owner in owners:getattr(locks,'starts',{}).pop(owner,None)
  if edits:place_released(edits,start,arms)
  keys=active(part)
  sel=matching(keys,t)
  if sel is None:sel=-1
  refresh()
  msg=f'Pose kept at {t*100:.3f}%   /   Ctrl+S to save' if edits else 'Unfrozen outside held range'
  status.config(text=msg,fg=mint)
  return
 else:
  try:
   a,b=[float(v.get())/100 for v in bounds]
   if not 0<=a<b<=1:raise ValueError()
  except ValueError:
   status.config(text='Enter a start and end from 0 to 100%',fg=gold);return
  # Capture exactly the last visible pose, including a playing frame at zero.
  pending={}
  include_model=1 in selected or pin_active()
  solve=use_hand_ik()
  for owner in roots:
   capture=set(family([owner])[1])
   if solve:capture.update(posekeys.hand_edit.members(owner))
   for i in sorted(capture):
    if i in locks or (owner not in model_ids and i in model_ids and not include_model):continue
    pending[i]=(owner,a,b,freeze.relative(renderer,i))
  rig=renderer.rig_values.copy()+freeze.values(renderer.camera_local)
  for owner,v in getattr(locks,'rigs',{}).items():
   if a<=locks[owner][2] and b>=locks[owner][1] and not all(abs(x-y)<1e-7 for x,y in zip(v,rig)):
    status.config(text='Different rig pose already held here. Capture inside that freeze or use a separate interval.',fg=gold);return
  snapshot()
  if not isinstance(locks,freeze.Locks):locks=freeze.Locks(locks)
  locks.update(pending)
  for owner in roots:
   if owner in pending:locks.rigs[owner]=rig;locks.starts[owner]=t
  msg='Pose held   /   Scrub, edit, then Add key or Unfreeze + key'
 playing=paused=False
 align();status.config(text=msg,fg=mint)
def tween(x):
 if part==magazine_id and part in local_nodes_at(x):return {}
 if not part or part not in stampcurves or has_pose(x) or frozen():return {}
 ids=pose_ids()
 visible=posekeys.evaluate(stampcurves,x,action)
 return {i:visible[names[i]] for i in ids if names[i] in visible}
def pose_group_links():
 # None keeps a purely local selection on its raw tracks. Even with no
 # links, one pose-driven node requires a common space for the group.
 if len(selected)<2 or frozen() or not renderer:return None
 active=attachment.active(links,t)
 follows={i:active[i][0] for i in moving_pose_ids(scope()) if i in active}
 if follows or set(selected).intersection(stamps.get(t,(None,{}))[1]):return follows
 for i in selected:
  if i in stampcurves and posekeys.evaluate({i:stampcurves[i]},t,action):return {}
 return None

def local_nodes_at(x):
 if pose_edge(x):return set()
 return {abs(i) for i,rows in tracks.items() if i and any(k[0]==x for k in rows)}

def moving_pose_ids(ids):
 # Absolute poses already anchor the model. Only raw tracks need the
 # inverse offset from group_ids() to counter the hand movement.
 anchored=held(1) or 1 in stamps.get(t,(None,{}))[1]
 if anchored and pin_active() and part not in model_ids:return set(ids)-model_ids
 return set(ids)

def group_free_nodes():
 # Parent edits must not put an absolute pose over an unselected
 # descendant's own local key or replace a separate attachment.
 independent=local_nodes_at(t)-set(selected)
 return moving_pose_ids(pose_ids())-attachment.active(links,t).keys()-independent_links(t,scope())-independent

def group_pivot():
 return freeze.values(sampled_transforms(t,{part},attachment.active(links,t))[part])

def use_hand_ik():
 if 'handvar' not in globals() or not handvar.get() or not renderer:return False
 if not part or not set(roots)<=posekeys.hand_edit.CHAINS.keys():return False
 # A whole-arm hold still accepts hand targets. Individually linked
 # joints retain their explicit parent, including animated offsets.
 if frozen():return set(roots)<=held_arms().keys()
 constrained=attachment.active(links,t)
 return not any(held(i) or i in constrained for h in roots for i in posekeys.hand_edit.members(h))

def hand_gesture(x):
 if not (frozen() or .0009<=x<=.9991 or pose_edge(x)):
  status.config(text='Choose a time between the locked endpoints',fg=gold);return None
 hand=posekeys.hand_edit
 if frozen():
  base={i:m.copy() for i,(owner,_,_,m) in locks.items() if owner in roots and held(i)}
  children={h:{i for i in base if locks[i][0]==h and i not in model_ids
               and i not in hand.CHAINS[h]} for h in roots}
  for h in roots:base[hand.CHAINS[h][3]]=np.eye(4)
  return ({part:freeze.values(base[part])},hand.Gesture(roots,base,children))
 if not hold_capacity(roots):return None
 fixed=attachment.active(links,x)
 existing=stamps.get(x,(None,{}))[1]
 pin_model=pin_active() and not held(1) and 1 not in fixed
 children={}
 ids={1} if pin_model else set()
 for h in roots:
  ids.update(hand.CHAINS[h])
  # Preserve local animation. Only independently pinned fingers need
  # a matching absolute transform to follow the new hand target.
  children[h]={i for i in family([h])[1] if i!=h and i not in model_ids
               and i not in fixed and not held(i) and (i in stampcurves or i in existing)}
  ids.update(children[h])
 base=sampled_transforms(x,ids,fixed)
 pins=frame_inputs(x)[0]
 for h in roots:
  children[h]={i for i in children[h] if names[i] in pins}
 return ({part:freeze.values(base[part])},hand.Gesture(roots,base,children,pin_model))

def hand_mode_changed():
 # Interpret pending numeric edits in the space where they were typed.
 target=handvar.get();handvar.set(not target)
 if not apply():return
 release();handvar.set(target);refresh()
 status.config(text='Hand IK   /   Select a hand and drag to pose its arm' if target else 'Local hand editing',fg=mint)

def fit_arm(delta=0):
 if not apply() or not use_hand_ik() or playing:return
 release()
 ctx=hand_gesture(t)
 if not ctx:return
 if writegroup(ctx,t,ctx[0][part],True,swivel_delta=delta,fit=not delta):
  refresh()
  status.config(text=('Elbow moved %+.0f°'%delta if delta else 'Arm fitted to hand')+'   /   Add key or Save',fg=mint)

def keygroup(x):
 if use_hand_ik():return hand_gesture(x)
 if (follows:=pose_group_links()) is not None:
  if not (.0009<=x<=.9991 or pose_edge(x)):
   status.config(text='Scrub between the locked endpoints',fg=gold);return None
  ids=group_free_nodes()|follows.keys()
  # Preserve local keys on explicitly selected nodes. An absolute stamp at the
  # same time would override the edited channel on the next rebuild.
  raw_ids=(local_nodes_at(x)&set(selected))-follows.keys()-stamps.get(x,(None,{}))[1].keys()
  if not hold_capacity(ids-raw_ids):return None
  # Capture a single baseline for the gesture, including external parents.
  base=sampled_transforms(x,ids|set(follows.values()),attachment.active(links,x))
  frames=local_group_frames(x,raw_ids,ids)
  return ({part:freeze.values(base[part])},('linked',ids,follows,base,frames))
 if attached():
  parent,m=attached()
  if x not in links[part] and len(links[part])>=64:
   status.config(text='Maximum 64 attachment keys per part',fg=gold);return None
  return ({part:freeze.values(m)},('attach',parent))
 if frozen():
  original={i:m.copy() for i,(_,_,_,m) in locks.items() if held(i)}
  if not part:original[0]=posekeys.matrix(held_values())
  return ({part:held_values()},original)
 if part and pose_active():
  original=copy.deepcopy(stamps[t][1])
  return ({part:freeze.values(original[part])},original)
 if not .0009<=x<=.9991:
  status.config(text='Select a node with an endpoint pose or scrub into the clip',fg=gold);return None
 original=tween(x)
 if part in original:
  if x not in stamps and len(stamps)>=max_poses:
   status.config(text='Delete a pose before adding more',fg=gold);return None
  return ({part:freeze.values(original[part])},original)
 poses={}
 for i in group_ids():
  ks=active(i);j=matching(ks,x)
  if j is None and len(ks)>=32:
   status.config(text=labels[i]+' has 32 keys',fg=gold);return None
  poses[i]=ks[j][1:] if j is not None else values_at(i,x)
 return (poses,(MoveGroup if raw() else Group)(part,poses,renderer.bones,pin_active()) if len(poses)>1 else None)
def local_group_frames(x,ids,moving):
 if not ids:return {}
 from viewport import layout
 # Cache the parent frame for XYZ and the unrotated frame for offsets.
 pins,pos,rot=frame_inputs(x)
 # A selected ancestor carries its local descendants unless a pinned
 # or independently attached intermediate node interrupts inheritance.
 parents=layout()
 carried={names[i] for i in moving}
 fixed=set(pins)|{names[i] for i in attachment.active(links,x)}
 def inherits(i):
  n=parents[names[i]]
  while n is not None:
   if n in carried:return True
   if n in fixed:return False
   n=parents[n]
  return False
 inherited={i for i in ids if inherits(i)}
 origin=posekeys.animation(action)[0][b'Bip01 Looking'][0]
 rig=posekeys.matrix(sample(x,tracks[0]))
 local={n:origin@np.linalg.solve(rig,m) for n,m in pins.items()}
 for i in ids:
  rot.pop(names[i],None);local.pop(names[i],None)
 bones=posekeys.frame_pose(action,x*90,0,rot,pos,local,renderer.preview_channels,attachment.active(links,x))[0]
 to_world=rig@np.linalg.inv(origin)
 frames={}
 for i in ids:
  channels=(-i,i)
  if i in inherited:
   # Local components follow the parent. The moving part's remaining
   # component can be interpolated in camera space by prop_knots.
   if i!=magazine_id or names[i] not in pins:
    frames[i]=None
    continue
   channels=[c for c in channels if not any(k[0]==x for k in tracks.get(c,()))]
  frames[i]=(to_world@bones[parents[names[i]]],to_world@bones[names[i]],
             {c:copy.deepcopy(tracks.get(c,[])) for c in channels},i in inherited)
 return frames

def local_group_rows(x,frames,base,moved):
 edits={}
 for i,frame in frames.items():
  if frame is None:continue
  parent,neutral,original,inherited=frame
  # For a moving parent the common group delta cancels in local space.
  target=base[i] if inherited else moved[i]
  for c,rows in original.items():
   before=base[i][:3,3] if c<0 else base[i][:3,:3]
   after=moved[i][:3,3] if c<0 else moved[i][:3,:3]
   if np.allclose(before,after,atol=1e-8,rtol=0):
    # Dragging back to the starting pose also withdraws a transient key.
    if c in tracks:edits[c]=rows
    continue
   if not rows:rows=[[u]+ground(i,u) for u in (0.,1.)] if c<0 else blank()
   j=next((j for j,k in enumerate(rows) if k[0]==x),None)
   if j is None and len(rows)>=32:
    status.config(text=labels[i]+' has 32 keys',fg=gold);return None
   if c<0:
    values=np.linalg.solve(parent,target)[:3,3].tolist()+[0.]*3
   else:
    values=node_sample(x,rows)
    angles=freeze.values(np.linalg.solve(neutral,target))[3:]
    # Use the last drag sample for winding only. Positions and rotations
    # still come from the fixed gesture baseline, so previews cannot drift.
    ref=next((k[4:] for k in tracks.get(c,()) if k[0]==x),values[3:])
    values[3:]=nearest_zxy(angles,ref).tolist()
   edits[c]=sorted([k for k in rows if k[0]!=x]+[[x]+values])
 return edits

def writegroup(context,x,vals,record=False,*,swivel_delta=0,fit=False):
 global sel,t,playing,paused
 poses,group=context
 if isinstance(group,posekeys.hand_edit.Gesture):
  try:data=group.edit(posekeys.matrix(vals),swivel_delta,fit)
  except ValueError as exc:
   status.config(text=str(exc),fg=gold);return False
  if record:snapshot()
  if frozen():
   update_hold(data)
   return True
  replace_local_keys(x,data)
  put_pose(x,stamps[x][0] if x in stamps else x,data)
  sel=-1;t=x;playing=paused=False
  status.config(text='Arm at reach limit' if group.limited else 'Hand IK   /   Add key or Save',fg=gold if group.limited else mint)
  return True
 if isinstance(group,tuple) and group[0]=='linked':
  _,ids,follows,base,frames=group
  delta=posekeys.matrix(vals)@np.linalg.inv(base[part])
  moved={i:delta@base[i] for i in ids}
  edits=local_group_rows(x,frames,base,moved)
  if edits is None:return False
  free={i:m for i,m in moved.items() if i not in follows and i not in frames}
  offsets={i:(p,np.linalg.solve(moved.get(p,base[p]),moved[i])) for i,p in follows.items()}
  if record:snapshot()
  for c,rows in edits.items():
   if rows:channel_rows(c)[:]=rows
   else:tracks.pop(c,None)
  sel=next((j for j,k in enumerate(keys) if k[0]==x),-1)
  if free:put_pose(x,stamps[x][0] if x in stamps else x,free)
  replace_with_offsets(x,offsets)
  for i,key in offsets.items():links[i][x]=key
  return True
 if isinstance(group,tuple) and group[0]=='attach':
  if record:snapshot()
  replace_with_offsets(x,{part})
  links[part][x]=(group[1],posekeys.matrix(vals))
  return True
 if isinstance(group,dict):
  if record:snapshot()
  if frozen():edit_hold(group,vals)
  else:put_pose(x,stamps[x][0] if x in stamps else x,posekeys.adjusted(group,part,vals,group_free_nodes()))
  return True
 result=group.solve(vals) if group else {part:list(vals)}
 if result is None:
  status.config(text='Unable to calculate linked pose.',fg=gold);return False
 if record:snapshot()
 for i,v in result.items():
  ks=active(i);j=matching(ks,x)
  if j is None:ks.append([x]+v);ks.sort()
  else:ks[j]=[x]+v
 sel=matching(keys,x);t=x;playing=paused=False
 return True
def edit_channels(x):
 ids=scope()
 return [(ks,j) for i,ks in tracks.items() if abs(i) in ids for j,k in enumerate(ks[1:-1],1) if k[0]==x]

def sampled_transforms(x,ids,active_links):
 # Sample just this frame from committed motion plus the visible preview.
 if not ids:return {}
 pins,pos,rot=frame_inputs(x)
 origin=posekeys.animation(action)[0][b'Bip01 Looking'][0]
 rig=posekeys.matrix(sample(x,tracks[0]))
 local={n:origin@np.linalg.solve(rig,m) for n,m in pins.items()}
 bones=posekeys.frame_pose(action,x*90,0,rot,pos,local,renderer.preview_channels,active_links)[0]
 return {i:rig@np.linalg.solve(origin,bones[names[i]]) for i in ids}

def retimed_offsets(x,y,moving,trial,channels):
 # Links override ordinary tracks. Move keyed components onto the offset
 # instead of creating a second, invisible key beneath an attachment.
 active_links=attachment.active(trial,y)
 raw={abs(c) for c in channels if c}
 follows={i:active_links[i][0] for i in moving|raw if i in active_links and x not in links.get(i,{})}
 # Do not create an offset on an independently linked descendant just
 # because it was part of the free pose at the source time.
 ids=scope()
 masked=moving & ((active_links.keys()-ids) | independent_links(y,ids))
 for i in masked:follows.pop(i,None)
 if not follows:return masked
 moving=moving-masked
 targets={i:stamps[x][1][i] for i in moving}
 raw_only=follows.keys()-moving
 source=sampled_transforms(x,raw_only,attachment.active(links,x))
 parents=set(follows.values())-moving
 world=sampled_transforms(y,parents|raw_only,active_links)
 for i in raw_only:
  target=world[i].copy()
  if -i in channels:target[:3,3]=source[i][:3,3]
  if i in channels:target[:3,:3]=source[i][:3,:3]
  targets[i]=target
 for i,parent in follows.items():
  ref=targets[parent] if parent in targets else world[parent]
  trial[i][y]=(parent,np.linalg.solve(ref,targets[i]))
 return set(follows)|masked

def retime(x,y):
 y=max(.001,min(.999,y))
 if x==y:return x
 ids=scope()
 moving=pose_members(x,ids)
 trial=copy.deepcopy(links)
 for i in ids:
  if x in trial.get(i,{}):trial[i][y]=trial[i].pop(x)
 try:
  channels={i:j for i,ks in tracks.items() if abs(i) in ids for j,k in enumerate(ks[1:-1],1) if k[0]==x}
  converted=retimed_offsets(x,y,moving,trial,channels)
  # Move an attachment as an offset. A free approach key at its
  # original time must not be copied under the new offset.
  converted.update(i for i in ids if x in links.get(i,{}) and links[i][x][0])
  attachment.validate(trial)
 except ValueError as err:status.config(text=str(err),fg=gold);return x
 if moving-converted and len(moving)<len(stamps[x][1]) and y not in stamps and len(stamps)>=max_poses:
  status.config(text='No room to split a shared pose',fg=gold);return x
 # As with attachment offsets, transfer only the moving component
 # into a destination pose. Leave the other component untouched.
 existing=stamps[y][1] if y in stamps else {}
 merge=({abs(c) for c in channels if c} & existing.keys())-converted-moving
 incoming=sampled_transforms(x,merge,attachment.active(links,x))
 merged={}
 for i,m in incoming.items():
  target=existing[i].copy()
  if -i in channels:target[:3,3]=m[:3,3]
  if i in channels:target[:3,:3]=m[:3,:3]
  merged[i]=target
 replaced=y in timeline_times()
 links.clear();links.update(trial)
 if moving:
  source,data=split_pose(x,ids)
  source=stamps[y][0] if y in stamps else (y if source==x else source)
  if converted:data=posekeys.hand_edit.subset(data,data.keys()-converted)
  if data:put_pose(y,source,data)
 for flags in flags_in(ids):
  if x in flags:flags[y]=flags.pop(x)
 for i,j in channels.items():
  ks=tracks[i];row=ks.pop(j)
  if abs(i) in converted or abs(i) in merge or abs(i) in moving:continue
  row[0]=y;ks[:]=sorted([k for k in ks if k[0]!=y]+[row])
 if merged:put_pose(y,stamps[y][0],merged)
 replace_local_keys(y,(moving-converted)|merge)
 written={i for i in converted & ids if y in trial.get(i,{}) and trial[i][y][0]}
 replace_with_offsets(y,written,overwrite=True)
 status.config(text='Merged at destination' if replaced else 'Key moved',fg=gold)
 return y
# Keep the UI origin in screen space, independently of the animated pivot.
click_origin=None
def anchor_at(e):
 global click_origin
 click_origin=(int(e.x),int(e.y))
def screen_axes():
 w,h=canvas.winfo_width(),canvas.winfo_height()
 x,y=click_origin if click_origin is not None else (w//2,h//2)
 x=max(0,min(w-1,x));y=max(0,min(h-1,y))
 # Fan all labels into the viewport. No axis can disappear end-on.
 radius=min(70,max(40,min(w,h)*.23))
 edge=radius+14
 sx=-1 if x>w-edge else 1
 sy=1 if y<edge else -1
 angles=(13,77,45) if x<edge or x>w-edge or y<edge or y>h-edge else (0,90,215)
 return [(x,y,x+sx*radius*math.cos(math.radians(a)),y+sy*radius*math.sin(math.radians(a))) for a in angles]
def axis_at(e):
 for j,(_,_,a,b) in enumerate(screen_axes()):
  if math.hypot(e.x-a,e.y-b)<=12:return j
 return None
def handles():
 canvas.delete('gizmo')
 if not part or playing or renderer is None:return
 axes=screen_axes()
 if not raw():draw_pivot(canvas,renderer,names[part],labels[part],axes,gold,bg)
 for j,(x,y,a,b) in enumerate(axes):
  color=['#ff8a7e','#78f0ac','#65bcff'][j]
  tag=('gizmo','axis'+str(j))
  canvas.create_line(x,y,a,b,fill=bg,width=5,tags='gizmo')
  canvas.create_line(x,y,a,b,fill=color,width=3,tags='gizmo')
  canvas.create_oval(a-11,b-11,a+11,b+11,fill=color,outline=bg,width=2,tags=tag)
  canvas.create_text(a,b,text='XYZ'[j],fill=bg,font=('DejaVu Sans',9,'bold'),tags=tag)
 canvas.create_oval(x-4,y-4,x+4,y+4,fill=fg,outline=bg,width=2,tags=('gizmo','origin'))
def release(e=None):
 global handle
 if e is not None and handle and handle[-1] is None and part:
  anchor_at(e);handles()
 elif e is not None and handle:
  # Tk may coalesce the last motion before a button release.
  _,x,y,dx,dy,_=handle
  if abs((e.x-x)*dx+(e.y-y)*dy)<1e-7:left_move(e)
 handle=None
def lockhint():
 status.config(text='Selection locked   /   Esc to deselect   /   Ctrl + click to group',fg=gold)
def deselect(e=None):
 global playing,paused,anchor,click_origin
 release();click_origin=None
 if not part:return
 if not apply():return
 playing=paused=False;anchor=0
 setselection([0]);align()
 status.config(text='Selection cleared   /   Click a part to select it',fg=mint)
def left_down(e):
 global handle
 release()
 if renderer is None:return
 ctrl=bool(getattr(e,'state',0)&4)
 if ctrl or not part:
  anchor_at(e)
  hit=renderer.pick(e.x,e.y)
  if hit:picknode(hit,ctrl)
  handles();return
 axis=axis_at(e) if not playing else None
 if axis is None:
  anchor_at(e);handles()
  status.config(text='Handles moved   /   Drag X, Y or Z to edit',fg=mint)
  return
 x,y,a,b=screen_axes()[axis]
 handle=(axis,e.x,e.y,a-x,b-y,None)
def left_move(e):
 global handle,sel,t
 if not handle:return
 j,x,y,dx,dy,origin=handle
 if origin is None:
  if abs((e.x-x)*dx+(e.y-y)*dy)<4*max(1,math.hypot(dx,dy)):return
  if not apply():return
  start_time=t
  if not frozen() and not (pose_edge(t) and part and (pose_active() or use_hand_ik())) and (t<.001 or t>.999):
   step=min(.5,1/frame_count())
   t=step if t<.001 else 1-step
   align()
  origin=keygroup(t)
  if not origin:return
  prior_history=history[:]
  snapshot()
  rotation=LocalRotation(origin[0][part],j) if not raw() else None
  handle=(j,x,y,dx,dy,(origin,history[-1],committed,prior_history,start_time,rotation))
 else:
  origin,previous,curves_at_start,prior_history,start_time,rotation=origin
  if not history or history[-1] is not previous or committed is not curves_at_start:
   release();return
 delta=((e.x-x)*dx+(e.y-y)*dy)/max(1,math.hypot(dx,dy))
 if abs(delta)<1e-7:
  # Back at the start: withdraw the entire gesture, including any keys
  # it created, without compiling other pending edits.
  restore_edit()
  history[:]=prior_history
  handle=(j,x,y,dx,dy,None)
  show_time(start_time);status.config(text='Drag cancelled',fg=mint);return
 if rotation is not None:vals=rotation.at(delta*.35)
 else:
  vals=origin[0][part].copy()
  vals[j]=round(vals[j]+delta*.035,4)
 if writegroup(origin,t,vals):refresh()
handle=None;prevlist=None
def save():
 global dirty,baseline,diskstate,locks,saved_state
 if not apply():return False
 # Holding is an editing aid. Never write a temporary hold over a clip.
 if locks and renderer is not None:
  active_ids=[i for i in locks if held(i)]
  if active_ids:
   if not (.001<=t<=.999 or pose_edge(t)):
    status.config(text='Place the held pose at an interior time before saving',fg=gold);return False
   if not hold_capacity(active_ids):return False
   data=posekeys.capture(renderer,active_ids)
   start=max(getattr(locks,'starts',{}).get(locks[i][0],t) for i in active_ids)
  arms=held_arms()
  snapshot();locks=freeze.Locks()
  if active_ids:place_released(data,start,arms)
  refresh()
 if pending:rebuild();refresh()
 if any(len(rows)>max_poses for rows in stampcurves.values()):
  status.config(text='Playback supports 64 pose segments per node. Reduce keys before saving.',fg=gold);return False
 data=serialize()
 try:
  current=disk()
  if current!=diskstate and current!=data and file==loaded_path:
   if not messagebox.askyesno('Newer files on disk','Another window changed this action. Replace the newer files with this window’s edits?'):return False
  for path,content in data.items():
   if current.get(path)==content:continue
   tmp=path.with_suffix(path.suffix+'.tmp')
   tmp.write_bytes(content);os.replace(tmp,path)
  if disk()!=data:raise OSError('The files changed during verification.')
 except OSError as e:
  badge.config(text='Save failed',fg=gold)
  messagebox.showerror('Save failed',str(e));return False
 baseline=diskstate=data;saved_state=authored_state()
 interrupt_retime();release()
 update_saved()
 status.config(text=action+' saved and verified   /   '+time.strftime('%H:%M:%S'),fg=mint)
 return True
def choose(i):
 global sel,t,playing,paused
 paused=False
 playing=False;sel=i;t=keys[i][0];refresh()
def align():
 global sel,t
 times=timeline_times()
 near=min(times,key=lambda x:abs(x-t))
 if abs(t-near)<1e-7:t=near
 sel=next((j for j,k in enumerate(keys) if k[0]==t),-1)
 refresh()
def form_state():return tuple(v.get() for v in values+times)
def refresh():
 global updating,shown_form,curves,stampcurves,sel
 # Replacing a local row with an offset can shift its old index onto a
 # different key. The playhead, not that index, owns the field selection.
 sel=next((j for j,k in enumerate(keys) if k[0]==t),-1)
 updating=True
 update_saved()
 listview()
 target=selected_visibility()
 if multi_visibility:vispicker.set(labels[target] if target is not None else 'Choose a part')
 if (multi_visibility or target is not None):vispanel.pack(fill='x',pady=4)
 else:vispanel.pack_forget()
 pinned=any(i in locks for i in selected)
 freezebtn.config(text='Unfreeze + key' if pinned else 'Freeze + rig',bg=gold if pinned else mint,state='normal' if part else 'disabled')
 for j,w in enumerate(rangeboxes):
  w.config(state='normal' if part and not pinned else 'disabled')
  if pinned:
   lock=next(locks[i] for i in selected if i in locks)
   shownranges[j].set(f'{lock[j+1]*100:g}')
  w.config(textvariable=shownranges[j] if pinned else bounds[j])
 displayed=keys[sel] if sel>=0 else [t]+sample(t)
 locked=sel in (0,len(keys)-1)
 keyed=0<t<1 and t in timeline_times()
 title.config(text=('KEY' if keyed else 'BETWEEN KEYS') if sel<0 else 'START   /   Neutral' if sel==0 else 'END   /   Neutral' if locked else 'KEY   %02d   /   %02d'%(sel+1,len(keys)))
 solving=use_hand_ik()
 if pose_active():
  title.config(text='KEY   /   '+f'{t*100:.3f}%')
  if part:
   displayed=[t]+freeze.values(stamps[t][1][part])
   locked=False
   limits.config(text='Pose in first-person space')
  else:locked=True
 elif part and not solving and (preview:=tween(t).get(part)) is not None:
  displayed=[t]+freeze.values(preview)
  limits.config(text='Interpolated pose')
 if frozen():
  title.config(text='HELD   /   Editable')
  limits.config(text='Edit held pose   /   Add key to place')
  displayed=[t]+held_values();locked=False
 follow=attached()
 parentlabel.config(text=(labels[part]+'  →  Attach to') if part else 'Select a child node')
 attachbtn.config(state='normal' if part else 'disabled')
 detachbtn.config(state='normal' if any(i in attachment.active(links,t) for i in selected) else 'disabled')
 movebutton.config(text='Move hand' if solving else 'Raw XYZ')
 for w in handbuttons:w.config(state='normal' if solving and not playing else 'disabled')
 if solving:
  displayed=[t]+(held_values() if frozen() else group_pivot())
  limits.config(text='Hand IK   /   Rig space')
  if pose_edge(t):locked=False
 elif pose_group_links() is not None:
  displayed=[t]+group_pivot()
  title.config(text='Group   /   '+labels[part])
  limits.config(text='Group pivot in first-person space')
 elif follow:
  displayed=[t]+freeze.values(follow[1]);locked=False
  title.config(text='Following '+labels[follow[0]])
  limits.config(text='Offset from parent')
 editable_time=frozen() or keyed
 for j,(w,v) in enumerate(zip(boxes,values)):
  w.config(state='normal')
  number=displayed[j]*(100 if j==0 else 1)
  v.set((('%.6f'%number).rstrip('0').rstrip('.') or '0') if raw() else '%.10g'%number)
  if raw() and j>3:v.set('—')
  if locked or (j==0 and not editable_time) or (raw() and j>3) or (part and not raw() and 1<=j<=3):w.config(state='disabled',disabledforeground=dim,disabledbackground=bg)
 for v,n in zip(times,dur):v.set(str(n))
 shown_form=form_state()
 updating=False;draw()
def apply(event=None):
 global t,sel,playing,paused
 if updating or form_state()==shown_form:return True
 try:
  duration=[int(v.get()) for v in times]
  if action=='Reload':
   if not (0<duration[0]<=0xffffffff and 60<=duration[1]<=5000):raise ValueError
   # Changing the clock alone must also work at a boundary or between keys.
   if duration!=dur and form_state()[:7]==shown_form[:7]:
    snapshot();dur[:]=duration;refresh();return True
  else:assert all(60<=v<=5000 for v in duration)
  if any(v.get()=='—' for v in values[1:4]):
   k=keys[sel].copy() if sel>=0 else [t]+sample(t)
  else:
   k=[0. if raw() and j>3 else float(v.get()) for j,v in enumerate(values)];k[0]/=100
  assert valid_pose(k[1:],bool(part))
  if frozen():assert 0<=k[0]<=1
  elif pose_edge(t) and (pose_active() or use_hand_ik()):k[0]=t
  elif sel<0 and t not in timeline_times():k[0]=t
  elif sel<0 or pose_active():assert .001<=k[0]<=.999
  elif attached():assert 0<=k[0]<=1
  elif 0<sel<len(keys)-1:assert .0009<=k[0]<=.9991
  else:k=keys[sel]
 except (ValueError,AssertionError):
  status.config(text='Check time order, duration or range',fg=gold);return False
 if sel<0 and playing:return True
 old=keys[sel] if sel>=0 else [t]+sample(t)
 if part and pose_active():old=[t]+freeze.values(stamps[t][1][part])
 elif part and (preview:=tween(t).get(part)) is not None:old=[t]+freeze.values(preview)
 if use_hand_ik() or pose_group_links() is not None:old=[t]+group_pivot()
 elif attached():old=[t]+freeze.values(attached()[1])
 if frozen():old=[t]+held_values()
 # Never write rounded preview fields back as authored keys.
 for j in range(7):
  if values[j].get()==shown_form[j]:k[j]=old[j]
 changed=any(abs(x-y)>1e-6 for x,y in zip(k[1:],old[1:]))
 # Resolve the typed percentage before deciding whether to save undo
 # history. The field supports smaller moves than the scrub snap radius.
 dest=k[0]
 if dest!=old[0] and not frozen():
  near=min(timeline_times(),key=lambda q:abs(q-dest))
  shown={float(fmt%(near*100)) for fmt in ('%.6f','%.10g')}
  if float(values[0].get()) in shown or abs(near-dest)<1e-14:dest=near
 if not frozen() and dest!=old[0]:dest=max(.001,min(.999,dest))
 moved=dest!=old[0]
 if not changed and not moved and duration==dur:
  refresh()
  return True
 # A combined transform and time edit is one transaction. Keep the
 # oldest undo entry too, in case snapshot() trims a full history.
 if moved and not frozen():prior_history=history[:]
 if changed:
  if playing:
   status.config(text='Pause before changing key values',fg=gold);return False
  ctx=keygroup(old[0])
  if not ctx or not writegroup(ctx,old[0],k[1:],True):return False
 else:snapshot()
 if moved:
  if frozen():
   t=k[0];sel=next((j for j,row in enumerate(keys) if row[0]==t),-1)
  else:
   result=retime(old[0],dest)
   if result==old[0]:
    # Validation rejected the move. Restore any simultaneous field edit
    # and let the caller know it must not continue its Add or Save.
    restore_edit()
    history[:]=prior_history
    refresh()
    return False
   t=result
 dur[:]=duration;refresh()
 return True
def key_all():
 if renderer is None:return
 if playing:
  status.config(text='Pause before keying the whole pose',fg=gold);return
 # A pending numeric field may already take a snapshot in apply().
 previous=history[-1] if history else None
 if not apply():return
 if not (0<t<1 or pose_edge(t)):
  status.config(text='Choose a time between the two locked endpoints',fg=gold);return
 ids=range(1,len(names))
 if not hold_capacity(ids):return
 release()
 # Draw before rebuilding. Exact local previews, holds and links all
 # participate in the editable viewport, including unselected siblings.
 draw()
 captured=posekeys.capture(renderer,ids)
 current=posekeys.place(action,t,captured,renderer.first)
 active_links=attachment.active(links,t)
 free={i:m for i,m in current.items() if i not in active_links}
 offsets={i:(p,np.linalg.solve(current[p],current[i])) if held(i) else (p,m)
          for i,(p,m) in active_links.items()}
 owners={locks[i][0] for i in locks if held(i)}
 if owners:free=posekeys.hand_edit.Targets(free,held_arms())
 source,existing=stamps.get(t,(t,{}))
 if (not owners and not pending and all(t in links[i] for i in offsets)
     and all(i in existing and np.allclose(existing[i],m,atol=1e-9,rtol=0) for i,m in free.items())):
  status.config(text=f'Whole pose already keyed at {100*t:.5f}%',fg=mint);return
 if not history or history[-1] is previous:snapshot()
 for i in list(locks):
  if locks[i][0] in owners:del locks[i]
 for owner in owners:
  getattr(locks,'rigs',{}).pop(owner,None)
  getattr(locks,'starts',{}).pop(owner,None)
 # Preserve independent visibility events. A linked node keeps its
 # parent-relative key instead of acquiring a conflicting absolute key.
 replace_local_keys(t,free)
 put_pose(t,source,free)
 replace_with_offsets(t,offsets)
 for i,row in offsets.items():links[i][t]=row
 rebuild();show_time(t)
 status.config(text=f'Whole pose keyed   /   {len(current)} nodes at {100*t:.5f}%   /   Ctrl+S to save',fg=mint)

def add():
 if use_hand_ik() and not frozen():
  if not apply() or playing:return
  existing=stamps.get(t,(None,{}))[1]
  if not set(roots)<=posekeys.hand_edit.groups(existing).keys():
   ctx=hand_gesture(t)
   if not ctx or not writegroup(ctx,t,ctx[0][part],True):return
  rebuild();show_time(t)
  status.config(text=f'Hand IK keyed at {100*t:.4f}%   /   Ctrl+S to save',fg=mint)
  return
 if pose_group_links() is not None:
  if not apply():return
  if playing:
   status.config(text='Pause before adding a key',fg=gold);return
  follows=pose_group_links()
  if follows is None:return
  if not (.0009<=t<=.9991 or pose_edge(t)):
   status.config(text='Scrub between the locked endpoints',fg=gold);return
  # Add fills missing nodes only. A simultaneous absolute pose would
  # mask an existing local XYZ or rotation key, even after reopening.
  local=local_nodes_at(t)
  missing=group_free_nodes()-local-stamps.get(t,(None,{}))[1].keys()
  offsets={i for i in follows if t not in links[i]}
  if missing or offsets:
   if not hold_capacity(missing|offsets):return
   active_links=attachment.active(links,t)
   data=sampled_transforms(t,missing,active_links)
   snapshot()
   if data:put_pose(t,stamps[t][0] if t in stamps else t,data)
   replace_with_offsets(t,offsets)
   for i in offsets:links[i][t]=copy.deepcopy(active_links[i])
  rebuild();show_time(t);return
 if attached():
  if not apply():return
  if t not in links[part] and len(links[part])<64:
   snapshot();replace_with_offsets(t,{part});links[part][t]=attached()
  rebuild();show_time(t);return
 if pending and not frozen() and (pose_active() or sel>=0):
  if not apply():return
  rebuild();refresh()
  status.config(text='Key changes applied   /   Ctrl+S to save file',fg=mint)
  return
 if frozen() and part:
  toggle_freeze();return
 if pose_active():
  if apply():rebuild();show_time(t);status.config(text=f'Key selected at {100*t:.4f}%   /   One key per time',fg=mint)
  return
 if not apply():return
 if playing:
  status.config(text='Pause before adding a key',fg=gold);return
 if pose_edge(t) and renderer:
  ids=pose_ids()
  snapshot()
  put_pose(t,t,sampled_transforms(t,ids,attachment.active(links,t)))
  rebuild();show_time(t);return
 if not .001<=t<=.999:
  status.config(text='Choose a time between the two locked endpoints',fg=gold);return
 ids=group_ids()
 if all(matching(active(i),t) is not None for i in ids):
  rebuild();show_time(keys[matching(keys,t)][0]);status.config(text=f'Key selected at {100*t:.4f}%',fg=mint);return
 ctx=keygroup(t)
 if ctx and writegroup(ctx,t,ctx[0][part],True):
  rebuild();refresh();status.config(text=f'Key added at {t*100:.2f}%   /   Ctrl+S to save',fg=mint)
def remove():
 global playing,paused
 if playing:return
 ids=scope()
 group=edit_channels(t)
 members=pose_members(t,ids)
 flag=[ks for ks in flags_in(ids) if t in ks]
 linked_ids=[i for i in ids if t in links.get(i,{})]
 if not (group or members or flag or linked_ids):
  status.config(text='Select a diamond to delete a key',fg=gold);return
 trial=copy.deepcopy(links)
 for i in linked_ids:del trial[i][t]
 try:attachment.validate(trial)
 except ValueError as err:status.config(text=str(err),fg=gold);return
 release();paused=False;snapshot()
 links.clear();links.update(trial)
 if members:split_pose(t,ids)
 for ks in flag:del ks[t]
 for ks,j in group:ks.pop(j)
 rebuild();show_time(t)
 status.config(text=f'Deleted selected channels at {t*100:.4f}%   /   Ctrl+Z to undo',fg=mint)
def play():
 global playing,start,paused
 if not playing and not apply():return
 if hasattr(loop,'pending'):root.after_cancel(loop.pending)
 playing=not playing;start=time.monotonic();paused=not playing
 if playing:loop()
 else:align()
def loop():
 global t,phase
 if not playing:return
 phase=(time.monotonic()-start)/float(speed.get())
 a,b=dur
 t=min(1,((phase*1000)%(a+b))/a)
 draw();loop.pending=root.after(16,loop)
from PIL import ImageTk
paused=False;phase=0;renderer=None;photo=None
def rest_view():
 if renderer is None or not apply():return
 choose(0)
 mode(True)
 status.config(text='First frame   /   Game camera reset',fg=mint)
def mode(first):
 if renderer is None:return
 renderer.first=first
 if first:renderer.fov=renderer.default_fov
 for w,active in ((fp,first),(orbit,not first)):
  w.configure(bg=mint if active else '#30414e',fg=bg if active else fg)
 draw()
def drag_start(e):canvas.origin=e.x,e.y
def rotate(e):
 if renderer is None:return
 x,y=canvas.origin
 renderer.orbit+=(e.x-x)*.008;renderer.height=max(-1.48,min(1.48,renderer.height+(e.y-y)*.008))
 drag_start(e);mode(False)
def zoom(e):
 if renderer is None:return
 z=.91 if e.num==4 or e.delta>0 else 1/.91
 if renderer.first:renderer.fov=max(32,min(115,renderer.fov*z))
 else:renderer.distance=max(22,min(180,renderer.distance*z))
 draw()
def init_view():
 global renderer
 try:
  from viewport import Viewport
  renderer=Viewport();renderer.select(action)
  if dirty:draw()
  else:
   rest_view()
   show_time(PROFILE['preview_start'])
   select_prop('Right hand')
   tool.set('Rotate');use_tool()
   status.config(text='Key all captures the whole pose   /   Ctrl+S saves edits',fg=mint)
 except Exception as e:
  import traceback
  (plugins/'viewport-error.log').write_text(traceback.format_exc())
  renderer=None
  canvas.delete('all');canvas.create_text(32,40,text='3D view unavailable   /   '+str(e),fill=gold,anchor='w')
def frame_inputs(x):
 global cached_frame
 if cached_frame is None or cached_frame[0]!=x:
  pins=posekeys.evaluate(stampcurves,x,action)
  cached_frame=(x,pins,*curves.evaluate(x,names))
 _,pins,pos,rot=cached_frame
 pins,pos,rot=pins.copy(),pos.copy(),rot.copy()
 renderer.preview_channels={}
 if pending and not playing:
  # Overlay only exact edits. The surrounding motion stays committed.
  for i,ks in tracks.items():
   if not i or len(ks)<=2:continue
   k=next((k for k in ks if k[0]==x),None)
   if k is None:continue
   # A keyed local channel also moves when the parent pose is edited.
   parent_edit=abs(i)==magazine_id and x in stamps and 1 in stamps[x][1]
   if not parent_edit and tuple(k) in committed[0].get(i,()):continue
   n=names[abs(i)]
   if i<0:pos[n]=k[1:4]
   else:rot[n]=k[1:]
   if abs(i)==magazine_id and n in pins and not held(abs(i)) and not (x in stamps and abs(i) in stamps[x][1]):
    renderer.preview_channels.setdefault(n,set()).add('position' if i<0 else 'rotation')
   else:pins.pop(n,None)
  if x in stamps:pins.update({names[i]:m for i,m in stamps[x][1].items()})
 pins.update({names[i]:m for i,(_,a,b,m) in locks.items() if a<=x<=b})
 return pins,pos,rot

def render_camera(w,h,instant):
 offset=sample(t,tracks[0],instant)
 if renderer.held_rig is not None:offset=renderer.held_rig[:6]
 renderer.rig_values=list(offset)
 return renderer.render(w,h,t,offset,instant)

def show_render(target,im):
 w,h=im.size
 image=getattr(target,'photo',None)
 if image is None or (image.width(),image.height())!=(w,h):
  target.photo=ImageTk.PhotoImage(im,master=target)
  target.delete('all')
  target.create_image(0,0,image=target.photo,anchor='nw',tags='scene')
  target.create_line(w//2-5,h//2,w//2+5,h//2,fill=mint,tags='center')
  target.create_line(w//2,h//2-5,w//2,h//2+5,fill=mint,tags='center')
 else:image.paste(im)
 target.itemconfigure('center',state='normal' if renderer.first else 'hidden')
 return target.photo

def draw(event=None):
 global photo
 w=canvas.winfo_width();h=canvas.winfo_height()
 if w<100 or h<2:return
 playbtn.config(text='Pause' if playing else 'Play loop')
 pose=sample(t)
 readout.config(text='%03d ms    /    %05.1f %%'%(round(t*dur[0]),t*100))
 if renderer:
  instant=phase if playing or paused else t*dur[0]/1000
  flags=visibility_tracks()
  renderer.visibility_modes={names[i]:visibility.at(keys,t) for i,keys in flags.items()} if multi_visibility else {}
  target=selected_visibility()
  if multi_visibility or target is not None:
   rows=flags.get(target,{})
   mode_id=visibility.at(rows,t) if target is not None else None
   for j,btn in enumerate(visbuttons):
    btn.config(state='normal' if target is not None else 'disabled',bg=mint if mode_id==j else '#30414e',fg=bg if mode_id==j else fg)
   visdelete.config(state='normal' if t in rows else 'disabled')
   for btn in visarrows:btn.config(state='normal' if rows else 'disabled')
   visinfo.config(text='Choose a part above' if target is None else ('◆ Key' if t in rows else 'At playhead')+f'   /   {visnames[mode_id]}')
  renderer.links={i:r for i,r in attachment.active(links,t).items() if not held(i)}
  renderer.locks,renderer.positions,renderer.offsets=frame_inputs(t)
  renderer.selection=part;renderer.highlight=[i for i in lit if i not in model_ids] if pin_active() else lit
  renderer.raw=raw()
  renderer.held_rig=freeze.rig_at(locks,t)
  photo=show_render(canvas,render_camera(w,h,instant))
  cameraLabel.config(text=f'{renderer.fov:.0f}°' if renderer.first else 'Right drag to orbit')
  if renderer.held_rig is not None:cameraLabel.config(text='Holding pose')
  handles()
  if part in flags and not getattr(renderer,'node_visibility',{}).get(names[part],renderer.spike_visible if part==visid else True) and (playing or t not in timeline_times()):stats.config(text=labels[part]+' hidden   /   Choose Show to make it visible',fg=gold)
  elif frozen():stats.config(text='Holding pose   /   Drag to edit   /   Add key to place',fg=gold)
  elif not playing and t in timeline_times() and 0<t<1:
   kinds=[]
   for i,ks in tracks.items():
    if abs(i) in scope() and any(k[0]==t for k in ks):
     kinds.append('XYZ' if i<0 else 'Rotation' if i else 'Rig')
   if pose_members(t,scope()):kinds.append('Pose')
   if any(t in ks for ks in flags_in(scope())):kinds.append('Visibility')
   for i in scope():
    if t in links.get(i,{}):kinds.append('Attach' if links[i][t][0] else 'Detach')
   stats.config(text='Key   /   '+' + '.join(dict.fromkeys(kinds)),fg=mint)
  elif use_hand_ik():stats.config(fg=mint,text='Hand IK   /   Move the hand or rotate around its wrist')
  elif raw():stats.config(fg=dim,text='Raw local   /   X %+.3f    Y %+.3f    Z %+.3f   /   Linear'%(tuple(pose[:3])))
  else:stats.config(fg=dim,text='X %+.2f    Y %+.2f    Z %+.2f      Yaw %+.1f    Pitch %+.1f    Roll %+.1f'%tuple(pose))
 line.delete('all');span=line.winfo_width()-48
 marks=markers(span)
 height=max(62,max(y for _,_,y in marks)+14)
 if int(line.cget('height'))!=height:line.config(height=height)
 for i in range(11):
  a=24+span*i/10;line.create_line(a,27,a,height-7,fill='#42525e');line.create_text(a,14,text=str(i*10),fill=dim)
 line.create_line(24,40,span+24,40,fill=dim)
 a=24+span*t;line.create_line(a,24,a,height-4,fill=fg,width=2)
 for x,a,y in marks:
  if y>40:line.create_line(a,40,a,y,fill=dim)
 for x,a,y in marks:
  current=abs(x-t)<1e-8
  line.create_polygon(a-8,y,a,y-8,a+8,y,a,y+8,fill=gold if current else mint,outline=fg if current else bg,width=1,tags=('diamond',str(x)))
drag=None
def seek(e):
 global playing,t,drag,paused
 paused=False
 if not apply():return
 move.grab=e.x;move.cancelled=False;move.started=False;playing=False;span=line.winfo_width()-48;t=max(0,min(1,(e.x-24)/span));drag=None
 y=getattr(e,'y',40)
 if y>=30:
  x,px,py=min(markers(span),key=lambda m:(m[1]-e.x)**2+(m[2]-y)**2)
  if abs(px-e.x)+abs(py-y)<=11:
   show_time(x)
   if 0<x<1:drag=x
   return
 align()
def show_time(x):
 global t,sel,paused
 paused=False
 t=x;sel=next((j for j,k in enumerate(keys) if k[0]==x),-1)
 refresh()
 status.config(text=f'Key at {100*x:.5f}%' if x in timeline_times() else f'{100*x:.5f}%',fg=mint)
def adjacent_pose(direction):
 global playing,paused
 if not apply():return
 playing=paused=False
 times=sorted(timeline_times(),reverse=direction<0)
 show_time(next((x for x in times if (x-t)*direction>1e-8),times[0]))
def inspect_keys():return keylist.inspect(sys.modules[__name__])
def step(delta):
 global t,playing,paused
 if not apply():return
 playing=paused=False
 t=max(0,min(1,t+delta/frame_count()))
 align()
def at_grab(x,span):
 return drag is not None and (x==move.grab or abs(x-(24+span*drag))<=.5)

def move(e):
 global t,sel
 if move.cancelled:return
 span=line.winfo_width()-48
 dest=max(0,min(1,(e.x-24)/span))
 if drag is None:
  t=dest;align();return
 if not move.started:
  start=move.grab if move.grab is not None else 24+span*drag
  if abs(e.x-start)<2:return
  move.prior_history=history[:]
  snapshot();move.started=True;move.entry=history[-1]
  affected=scope()|pose_members(drag,scope())
  move.original=[(ks,copy.deepcopy(ks)) for c,ks in tracks.items() if abs(c) in affected]
  move.links=copy.deepcopy(links);move.before=dict(stamps);move.flags=copy.deepcopy(visibility_tracks())
 if not history or history[-1] is not move.entry:
  interrupt_retime();return
 for ks,prior in move.original:ks[:]=copy.deepcopy(prior)
 links.clear();links.update(copy.deepcopy(move.links))
 stamps.clear();stamps.update(move.before)
 for i,flags in visibility_tracks().items():
  flags.clear();flags.update(move.flags[i])
 # A mouse pixel may represent several precise key times. Returning
 # to the original grab point or center must take priority over snapping.
 rejected=False
 if at_grab(e.x,span):
  dest=drag
 else:
  nearest=min((q for q in timeline_times() if 0<q<1 and q!=drag),key=lambda q:abs(q-dest),default=None)
  if nearest is not None and abs(nearest-dest)*span<=4:dest=nearest
  else:dest=round(dest,6)
  requested=max(.001,min(.999,dest))
  dest=retime(drag,requested)
  rejected=dest==drag and requested!=drag
 if dest==drag:
  history[:]=move.prior_history
  move.started=False;move.entry=None;move.prior_history=[]
 if rejected:
  # Keep the validation message instead of replacing it with the time.
  t=drag
  refresh()
 else:show_time(dest)
def interrupt_retime():
 # A late mouse event must never replay a snapshot into another clip,
 # selection or undo state. Keep the current edit for the save prompt.
 if drag is not None:
  end_retime()
  move.cancelled=True

def end_retime(e=None):
 global drag
 if e is not None and move.started and at_grab(e.x,line.winfo_width()-48):
  move(e)
 drag=None;move.cancelled=False;move.started=False
 move.grab=None;move.entry=None;move.prior_history=[]
 move.original=[];move.before={};move.flags={};move.links={}
end_retime()
def open_files():
 import subprocess
 try:
  subprocess.Popen([sys.executable,str(base/'studio.py'),'--game',str(game_data.parent),
                    '--work-dir',str(launch_options.work_dir)])
 except OSError as error:
  messagebox.showerror('Cannot open files',str(error),parent=root)


def export_kf():
 from tkinter import filedialog
 from tempfile import TemporaryDirectory
 if renderer is None:
  messagebox.showerror('Export KF','Load a 3D preview first.',parent=root)
  return
 template=PROFILE.get('kf_template')
 types=[('Fallout 3 animation','*.kf *.KF')]
 if template is None:
  name=filedialog.askopenfilename(parent=root,filetypes=types,
                                  title='Choose the matching first-person KF for its animation group and events')
  if not name:return
  template=Path(name).resolve()
 if PROFILE['sample']:
  target=filedialog.askdirectory(parent=root,title='Choose a new output folder for Data/Meshes')
 else:
  target=filedialog.asksaveasfilename(parent=root,title='Export Fallout 3 animation',filetypes=types,
                                      defaultextension='.kf',initialfile=template.name,initialdir=plugins)
 if not target:return
 try:
  from export_kf import bake
  path=Path(target).resolve()
  if path.is_relative_to(PROFILE['game']):
   raise ValueError('Choose a destination outside the game folder.')
  if not PROFILE['sample']:
   if path.suffix.lower()!='.kf':raise ValueError('Choose a .kf file.')
   if path==template:raise ValueError('Choose a different file to keep the original KF intact.')
  if not save():return
  status.config(text='Exporting KF…',fg=mint)
  root.update_idletasks()
  encoded=bake(sys.modules[__name__],template=template)
  if PROFILE['sample']:
   from sample.chinese import write_export
   write_export(path,encoded,PROFILE['mesh_path'])
   result=path.name+'/Data/Meshes'
  else:
   with TemporaryDirectory(dir=path.parent) as tmp:
    staged=Path(tmp)/'output.kf'
    staged.write_bytes(encoded)
    os.replace(staged,path)
   result=path.name
  status.config(text='Exported '+result,fg=mint)
 except Exception as error:
  status.config(text='KF export failed',fg=gold)
  messagebox.showerror('Export KF',str(error) or type(error).__name__,parent=root)

top=frame(root,fill='x',padx=22,pady=16)
label(top,'ViewPose',mint,19,side='left')
if item_label:label(top,item_label,fg,13,side='left',padx=12)
button(top,'Open files…',open_files)
tools=frame(top,side='right');badge=label(tools,'',mint,11,side='left',padx=10);button(tools,'Undo',undo);button(tools,'Reset',reset);button(tools,'Save edits',save)
button(tools,'Export KF…',export_kf,True)
bar=frame(root,side='bottom',fill='x',padx=22,pady=12)
status=label(bar,'Ready',mint,10,side='left')
posebar=frame(bar,side='right')
button(posebar,'‹ Key',lambda:adjacent_pose(-1))
button(posebar,'Key ›',lambda:adjacent_pose(1))
button(posebar,'Copy pose   Ctrl+C',copy_pose)
button(posebar,'Paste   Ctrl+V',paste_pose,True)
body=frame(root,fill='both',expand=True,padx=22)
nodes=frame(body,panel,side='left',fill='y',padx=(0,10))
label(nodes,'NODES   /   HANDS',mint,11,anchor='w',pady=8,padx=10)
partlabel=label(nodes,'Full rig',gold,11,anchor='w',padx=8,pady=6)
tool=tk.StringVar(value='Move')
buttons=frame(nodes,panel,fill='x',padx=4,pady=4)
for name in ['Move','Rotate']:
 toolbutton=tk.Radiobutton(buttons,text='Raw XYZ' if name=='Move' else name,indicatoron=False,variable=tool,value=name,command=use_tool,selectcolor='#22695e',bg=bg,fg=fg,activeforeground=mint,activebackground=bg,bd=0,padx=6,pady=6)
 toolbutton.pack(side='left',expand=True,fill='x')
 if name=='Move':movebutton=toolbutton
quick=frame(nodes,panel,fill='x',padx=3,pady=4)
for key,group in [('Left',['Left']),('Right',['Right']),('Both',['Left','Right'])]:
 tk.Button(quick,text=key,command=lambda g=group:lockhint() if part else hands(g),font=('DejaVu Sans',9),bg='#30414e',fg=fg,relief='flat',padx=3,pady=4).pack(side='left',fill='x',expand=True,padx=1)
pin=tk.BooleanVar(value=False)
if PROFILE.get('independent_model'):
 label(nodes,'Model independent',mint,9,pady=3)
else:
 tk.Checkbutton(nodes,text='Pin model',variable=pin,command=draw,bg=panel,fg=fg,selectcolor=bg,activebackground=panel,activeforeground=mint).pack()
clearbtn=tk.Button(nodes,text='Deselect   Esc',command=deselect,bg='#33534f',fg=mint,relief='flat',pady=5)
clearbtn.pack(fill='x',padx=6,pady=3)
freezebtn=button(frame(nodes,panel,fill='x',padx=3,pady=3),'Freeze',toggle_freeze,True,fill='x',expand=True)
from tkinter import ttk
parentlabel=label(nodes,'ATTACH TO',mint,10,pady=3)
parentvar=tk.StringVar(value=labels[1])
parentbox=ttk.Combobox(nodes,textvariable=parentvar,values=labels[1:],state='readonly',width=17)
parentbox.pack(fill='x',padx=6,pady=2)
attachbar=frame(nodes,panel,fill='x',pady=2)
attachbtn=button(attachbar,'Attach',attach_key,True,expand=True,fill='x')
detachbtn=button(attachbar,'Detach',lambda:attach_key(True),expand=True,fill='x')
ranges=frame(nodes,panel,pady=3)
bounds=[tk.StringVar(value=v) for v in ('0','100')]
shownranges=[tk.StringVar(),tk.StringVar()]
rangeboxes=[entry(ranges,v,5) for v in bounds]
rangeboxes[0].pack(side='left');label(ranges,'% to ',dim,9,side='left')
rangeboxes[1].pack(side='left');label(ranges,'%',dim,9,side='left')
handtools=frame(nodes,panel,fill='x',padx=4,pady=2)
handvar=tk.BooleanVar(value=True)
tk.Checkbutton(handtools,text='Hand IK',variable=handvar,command=hand_mode_changed,bg=panel,fg=mint,selectcolor=bg,activebackground=panel,activeforeground=mint,font=('DejaVu Sans',9)).pack(side='left',expand=True)
handbuttons=[]
for caption,delta in [('Fit arm',0),('−5°',-5),('+5°',5)]:
 w=tk.Button(handtools,text=caption,command=lambda step=delta:fit_arm(step),bg='#30414e',fg=fg,relief='flat',font=('DejaVu Sans',9),padx=3,pady=3)
 w.pack(side='left',padx=1,expand=True);handbuttons.append(w)
label(nodes,'Elbow swivel   −5° / +5°',dim,9,pady=2)
label(nodes,'◆  Keyed node',dim,9,side='bottom',pady=6)
scroll=tk.Scrollbar(nodes);scroll.pack(side='right',fill='y')
tree=tk.Listbox(nodes,width=18,font=('DejaVu Sans',10),height=12,exportselection=False,bg=panel,fg=fg,selectbackground=mint,selectforeground=bg,relief='flat',highlightthickness=0,activestyle='none',yscrollcommand=scroll.set)
scroll.config(command=tree.yview);tree.pack(fill='both',expand=True)
tree.configure(selectmode=tk.EXTENDED)
tree.bind('<Button-1>',picklist)
tree.bind('<B1-Motion>',lambda e:'break')
tree.bind('<ButtonRelease-1>',lambda e:'break')
aside=frame(body,panel,side='right',fill='y',padx=(14,0))
title=label(aside,'',gold,12,anchor='w',padx=18,pady=16)
values=[];boxes=[];times=[];dlabels=[];dboxes=[]
for i,name in enumerate(['Time  %','X','Y','Z','Yaw  °','Pitch  °','Roll  °','Clip  ms','Hold  ms']):
 if i==7:dtitle=label(aside,'CLIP   /   Preview hold',mint,9,anchor='w',padx=18,pady=8)
 row=frame(aside,panel,fill='x',padx=18,pady=4);field=label(row,name,fg,10,side='left')
 v=tk.StringVar();w=entry(row,v,13);w.pack(side='right',ipady=4,padx=(18,0));w.bind('<Return>',apply);w.bind('<FocusOut>',apply)
 if i<7:values.append(v);boxes.append(w)
 else:times.append(v);dlabels.append(field);dboxes.append(w)
limits=label(aside,'Rig position ±32   /   Free rotation',dim,9,pady=8)
button(frame(aside,panel,pady=4),'Apply values',apply)
vispanel=tk.Frame(aside,bg=panel)
visnames=['Follow animation','Show','Hide']
multi_visibility=bool(PROFILE.get('visibility_nodes'))
if multi_visibility:
 vishead=frame(vispanel,panel,fill='x',padx=6,pady=4)
 label(vishead,'Visibility',mint,9,side='left')
 vispicker=ttk.Combobox(vishead,state='readonly',values=[labels[i] for i in visibility_files()],width=14)
 vispicker.pack(side='right')
 def choose_visibility_node(event):
  i=labels.index(vispicker.get())
  pickmany([i])
  tree.see(i)
 vispicker.bind('<<ComboboxSelected>>',choose_visibility_node)
elif visid is not None:label(vispanel,labels[visid].upper()+' VISIBILITY   /   Set key',mint,9,pady=3)
visrow=frame(vispanel,panel,fill='x',padx=5)
visbuttons=[]
for j,name in enumerate(visnames):
 w=tk.Button(visrow,text=name,command=lambda i=j:visibility_key(i),relief='flat',font=('DejaVu Sans',9),padx=2,pady=5)
 w.pack(side='left',expand=True,fill='x',padx=1);visbuttons.append(w)
visinfo=label(vispanel,'',fg,9,pady=3)
visnav=frame(vispanel,panel);visarrows=[]
for direction,caption in [(-1,'◀'),(0,'Delete flag'),(1,'▶')]:
 w=button(visnav,caption,lambda n=direction:visit_visibility(n) if n else visibility_key(None))
 if not direction:visdelete=w
 else:visarrows.append(w)
left=frame(body,fill='both',expand=True)
modes=frame(left,fill='x',pady=4)
button(modes,'First frame',rest_view)
fp=button(modes,'First person',lambda:mode(True),True)
orbit=button(modes,'Orbit',lambda:mode(False))
def select_prop(name):
 i=labels.index(name)
 pickmany([i]);tree.see(i)
for name in PROFILE['quick_nodes']:
 button(modes,name,lambda n=name:select_prop(n))
cameraLabel=label(modes,'',dim,9,side='left',padx=6)
canvas=tk.Canvas(left,bg=panel,highlightthickness=0,width=1,height=240)
canvas.pack(fill='both',expand=True)
canvas.bind('<Button-3>',drag_start);canvas.bind('<B3-Motion>',rotate)
canvas.bind('<ButtonRelease-1>',release)
canvas.bind('<Button-1>',left_down);canvas.bind('<B1-Motion>',left_move)
for ev in ('<Button-4>','<Button-5>','<MouseWheel>'):canvas.bind(ev,zoom)
canvas.create_text(24,34,text='Loading first-person meshes…',fill=mint,anchor='w')
stats=label(left,'',dim,10,pady=4)
controls=frame(left,fill='x',pady=10);playbtn=button(controls,'Play loop',play,True);speed=tk.StringVar(value='1')
label(controls,' Slowdown',dim,9,side='left');tk.OptionMenu(controls,speed,'1','2','3','5','10').pack(side='left')
button(controls,'−1 frame',lambda:step(-1))
button(controls,'+1 frame',lambda:step(1))
readout=label(controls,'',gold,11,side='right')
line=tk.Canvas(left,bg=panel,highlightthickness=0,height=72);line.pack(fill='x')
line.bind('<ButtonRelease-1>',end_retime);line.bind('<Button-1>',seek);line.bind('<B1-Motion>',move)
actions=frame(left,fill='x',pady=10);button(actions,'+ Add key',add)
keyallbtn=button(actions,'Key all',key_all)
button(actions,'Delete key',remove);button(actions,'All keys',inspect_keys,True);linked=tk.BooleanVar(value=False)
tk.Checkbutton(actions,text='Include children',variable=linked,bg=bg,fg=fg,activebackground=bg,activeforeground=mint,selectcolor=panel,command=changed_scope).pack(side='left')
for w in [canvas,line]:w.bind('<Configure>',draw)
def close():
 if apply() and (not dirty or messagebox.askyesno('Unsaved track','Discard unsaved changes?')):
  root.destroy()
root.protocol('WM_DELETE_WINDOW',close)
root.bind('<Escape>',deselect)
root.bind('<Control-c>',copy_pose);root.bind('<Control-v>',paste_pose)
root.bind('<Control-s>',lambda e:save());root.bind('<Control-z>',lambda e:undo())
refresh()
root.after(120,init_view)
if __name__=='__main__':
 root.mainloop()
