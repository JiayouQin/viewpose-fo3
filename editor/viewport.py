from functools import lru_cache
from assets import N, nif, stream
from project import PROFILE
from parts import names, parts
from freeze import rigid
model=PROFILE['mesh']
visibility_target=parts.get(PROFILE.get('visibility_node'),'').encode()
import numpy as np, moderngl as gl
from scipy.spatial.transform import Rotation
from PIL import Image
def matrix(m):return np.array(m.as_list()).T.copy()
def qval(q):return [q.x,q.y,q.z,q.w]
def bind(node):return matrix(node.get_transform())
from scipy.interpolate import BSpline
from scipy.spatial.transform import Slerp
@lru_cache(None)
def mesh(name):
 return PROFILE['weapon'] if name==model else nif(name, archive_only=True)

def spline(vs,clock):
 n=len(vs)
 knots=np.r_[np.full(3,clock[0]),np.linspace(clock[0],clock[-1],n-2),np.full(3,clock[-1])]
 return BSpline(knots,vs,3)(clock)

def sample_sequence(seq,skel,*,skeleton_only=False,samples=91,times=None):
 if times is None:times=np.linspace(0,1,samples)
 clock=seq.start_time+np.asarray(times)*(seq.stop_time-seq.start_time)
 tracks={}
 for block in seq.controlled_blocks:
  if hasattr(block.interpolator,'translation'):
   tracks.setdefault(block.get_node_name(),[]).append((block.priority,block.interpolator))
 result={}
 def visit(n,parent):
  m=np.tile(bind(n),(len(clock),1,1))
  # A rotation-only layer inherits translation from the lower priority clip.
  for priority,p in sorted(tracks.get(n.name,()),key=lambda pair:pair[0]):
   v=np.array(p.translation.as_list());q=np.array(qval(p.rotation))
   if hasattr(p,'get_translations'):
    vs=list(p.get_translations());qs=list(p.get_rotations())
    if vs:v=spline(vs,clock)
    if qs:q=spline(np.array(qs)[:,[1,2,3,0]],clock)
   elif p.data:
    keys=p.data.translations.keys
    if keys:
     v=np.array([np.interp(clock,[k.time for k in keys],[k.value.as_list()[j] for k in keys]) for j in range(3)]).T
    if p.data.rotation_type==4:
     angles=np.zeros((len(clock),3))
     for axis,group in enumerate(p.data.xyz_rotations):
      if group.keys:angles[:,axis]=np.interp(clock,[k.time for k in group.keys],[k.value for k in group.keys])
     q=Rotation.from_euler('xyz',angles).as_quat()
    keys=p.data.quaternion_keys
    if keys:
     times=[k.time for k in keys];rot=Rotation.from_quat([qval(k.value) for k in keys])
     q=Slerp(times,rot)(clock.clip(times[0],times[-1])).as_quat() if len(keys)>1 else rot.as_quat()[0]
   if abs(v).max()<1000:m[:,:3,3]=v
   if abs(q).max()<2 and np.linalg.norm(q)>0.1:m[:,:3,:3]=Rotation.from_quat(q).as_matrix()
  world=parent@m
  result[n.name]=world
  for child in n.children:
   if isinstance(child,N.NiNode):visit(child,world)
 visit(next(n for n in skel.blocks if getattr(n,'name',None)==b'Bip01 Looking'),np.eye(4))
 if not skeleton_only:visit(mesh(model).roots[0],result[b'Weapon'])
 return result
def geometry(n):
 d=n.data
 v=np.array([p.as_list() for p in d.vertices])
 normals=np.array([p.as_list() for p in d.normals]) if d.has_normals else np.tile([0.,0.,1.],(len(v),1))
 uv=np.array([(p.u,p.v) for p in d.uv_sets[0]]) if len(d.uv_sets) else np.zeros((len(v),2))
 tex=next((p.texture_set.textures[0].decode(errors='replace') for p in n.properties
           if getattr(p,'texture_set',None) and p.texture_set.textures),'')
 return v,normals,uv,np.array(list(d.get_triangles()),'i4'),tex

@lru_cache(None)
def animation(action):
 # A vanilla first-person camera supplies unanimated bones and the reference
 # frame. The imported animation overrides its weapon and hand transforms.
 skel=mesh('characters/_1stperson/skeleton.nif')
 seq=mesh('characters/_1stperson/2haaim.kf').roots[0]
 return [sample_sequence(seq,skel)]
@lru_cache(None)
def layout():
 parent={}
 def walk(n,p):
  parent[n.name]=p
  for c in n.children:
   if isinstance(c,N.NiNode):walk(c,n.name)
 walk(next(n for n in mesh('characters/_1stperson/skeleton.nif').blocks if getattr(n,'name',None)==b'Bip01 Looking'),None)
 walk(mesh(model).roots[0],b'Weapon')
 # Imported world-space tracks can keep the model independent of hand edits.
 # Use the same parent for picking, transforms, local XYZ and key operations.
 if PROFILE.get('independent_model'):
  parent[names[1]]=b'Bip01 Looking'
 return parent

@lru_cache(8)
def preview_pose(t):
 # Decode at the actual playhead, including subframes. The ordinary 91-sample
 # animation layer supplies the game's camera and any untracked mesh binds.
 layer=animation('Reload')[0]
 f=t*90;j=min(int(f),89);u=f-j
 def original(name):
  return rigid(layer[name][j]*(1-u)+layer[name][j+1]*u)
 camera=original(b'Camera1st')
 sample=PROFILE['preview_clip'].sample(t,camera)
 result={};changed=set()
 for name,parent in layout().items():
  if name==b'Camera1st':
   result[name]=camera
  elif name in sample:
   result[name]=sample[name];changed.add(name)
  elif parent in changed:
   result[name]=result[parent]@np.linalg.solve(original(parent),original(name))
   changed.add(name)
  else:
   result[name]=original(name)
 return result

def frame_pose(action,frame,blend,offsets,positions=None,locks=None,preview=None,links=None):
 imported=preview_pose(frame/90)
 bones={};transforms={}
 hierarchy=layout()
 if links:
  from attachment import order
  from parts import names as node_names
  hierarchy=order(tuple((i,p) for i,(p,m) in links.items()))
  targets={node_names[i]:(node_names[p],m) for i,(p,m) in links.items()}
 for name,parent in hierarchy.items():
  b=imported[name]
  inherited=transforms.get(parent)
  m=inherited@b if inherited is not None else b
  if name in offsets:
   xyz=offsets[name]
   local=np.eye(4);local[:3,:3]=Rotation.from_euler('ZXY',xyz[3:],degrees=True).as_matrix()
   local[:3,3]=xyz[:3]
   m=m@local
  if positions and name in positions:
   m=m.copy()
   m[:3,3]=bones[parent][:3,:3]@positions[name][:3]+bones[parent][:3,3]
  if locks and name in locks:
   channels=preview.get(name) if preview else None
   if channels:
    m=m.copy()
    if 'position' not in channels:m[:3,3]=locks[name][:3,3]
    if 'rotation' not in channels:m[:3,:3]=locks[name][:3,:3]
   else:m=locks[name]
  if links and name in targets:
   target,relative=targets[name]
   m=bones[target]@relative
  if (links and name in targets) or name in offsets or (positions and name in positions) or (locks and name in locks):
   transforms[name]=m@np.linalg.inv(b)
  elif inherited is not None:transforms[name]=inherited
  bones[name]=m
 visible=PROFILE['preview_clip'].visible(visibility_target,frame/90)
 return bones,visible

@lru_cache(None)
def model_visibility():
 # Some groups have no surface of their own and start hidden in the mesh.
 return {n.name:not (n.flags&1) for n in mesh(model).blocks if isinstance(n,N.NiNode)}

def preview_visibility(clip,t,modes,parents):
 states={}
 def resolve(node):
  if node not in states:
   mode=modes.get(node,0)
   if mode:
    states[node]=mode==1
   else:
    shown=clip.visible(node,t) if node in clip.events else defaults.get(node,True)
    states[node]=shown and (node not in parents or resolve(parents[node]))
  return states[node]
 defaults=model_visibility()
 for node in defaults.keys() | modes.keys() | parents.keys() | clip.events.keys():
  resolve(node)
 return states

class Surface:
 def __init__(self,x,n):
  v,ns,self.uv,self.tris,self.tex=geometry(n)
  self.tris=self.tris.reshape(-1,3)
  self.pos=v;self.ns=ns
  if n.skin_instance:
   si=n.skin_instance
   self.bones=[b.name for b in si.bones]
   self.bind=np.array([matrix(b.get_transform()) for b in si.data.bone_list])
   weights=np.zeros((len(v),len(self.bones)))
   for j,b in enumerate(si.data.bone_list):
    for item in b.vertex_weights:weights[item.index,j]=item.weight
   weights/=weights.sum(axis=1,keepdims=True)
   self.weights=weights
   ids=np.array([names.index(b) if b in names else 0 for b in self.bones])
   self.ids=ids[weights.argmax(axis=1)]
  else:
   self.parent=next(q.name for q in x.blocks if isinstance(q,N.NiNode) and n in q.children)
   self.bind=bind(n)
   self.ids=np.full(len(v),names.index(self.parent) if self.parent in names else 1)
 def update(self,bones,selection,active=True):
  if hasattr(self,'weights'):
   mat=np.array([bones[k] for k in self.bones])@self.bind
   m=(self.weights@mat.reshape(-1,16)).reshape(-1,4,4)
   pos=np.einsum('ijk,ik->ij',m[:,:3,:3],self.pos)+m[:,:3,3]
   ns=np.einsum('ijk,ik->ij',m[:,:3,:3],self.ns)
  else:
   m=bones[self.parent]@self.bind
   pos=self.pos@m[:3,:3].T+m[:3,3];ns=self.ns@m[:3,:3].T
  if not active:pos[:]=0
  self.current=pos
  return np.column_stack((pos,ns,self.uv,np.isin(self.ids,selection))).astype('f4')
def surfaces():
 for item in (model,'characters/_male/righthand1st.nif','characters/_male/lefthand1st.nif','armor/vaultsuit/m/outfit.nif'):
  x=mesh(item)
  for n in x.blocks:
   if not isinstance(n,N.NiTriBasedGeom) or n.flags&1:continue
   if item.startswith('armor') and n.name not in (b'Arms',b'PipBoyOff'):continue
   if not n.data or not n.data.num_vertices:continue
   surface=Surface(x,n)
   surface.is_model=item==model
   yield surface

class Viewport:
 def __init__(self):
  self.visibility_modes={}
  self.node_visibility={}
  self.visibility_parents={k.encode():v.encode() for k,v in PROFILE.get('visibility_parents',{}).items()}
  try:self.ctx=c=gl.create_standalone_context(backend='egl')
  except Exception:self.ctx=c=gl.create_standalone_context()
  self.prog=p=c.program(vertex_shader="""#version 330
  in vec3 a,na; in float selected; out float highlight;
  in vec2 uv;
  out vec2 st;
  out vec3 normal;
  out vec3 world;
  uniform mat4 vp,rig;

  void main(){
   vec4 point=rig*vec4(a,1.);
   world=point.xyz;
   gl_Position=vp*point;
   st=uv; normal=mat3(rig)*na; highlight=selected;
  }""",fragment_shader="""#version 330
  in vec2 st; in float highlight;
  in vec3 normal,world;
  uniform sampler2D albedo;
  uniform vec3 eye;
  out vec4 color;
  void main(){
   vec3 n=normalize(normal),v=normalize(eye-world);
   vec3 l=normalize(vec3(-.56,-.45,.95));
   vec3 base=texture(albedo,st).rgb;
   float key=max(dot(l,n),0.);
   float fill=max(dot(normalize(vec3(1.,.7,.4)),n),0.);
   float rim=pow(1.-abs(dot(n,v)),3.);
   vec3 spec=vec3(.18)*pow(max(0.,dot(normalize(l+v),n)),26.);
   color=vec4(base*(vec3(.68,.73,.8)+vec3(.97,.93,.82)*key+vec3(.58,.62,.67)*fill)+spec+vec3(.09,.13,.15)*rim,1.);
   color.rgb=mix(color.rgb,vec3(.22,.93,.8),highlight*.36);
  }""")
  self.parts=[];textures={};self.selection=0;self.highlight=[];self.offsets={};self.positions={};self.raw=False
  self.size=None;self.orbit=1.15;self.height=.26;self.distance=91;self.first=True;self.default_fov,self.aspect=55,16/9;self.fov=self.default_fov;self.hands=True;self.rect=(0,0,1,1)
  for surf in surfaces():
   name=surf.tex
   if name not in textures:
    try:im=Image.open(stream(name)).convert('RGB')
    except (OSError,ValueError,KeyError,NotImplementedError):
     # Meshes outside Data can have external or missing texture paths.
     im=Image.new('RGB',(1,1),(151,158,161))
    tex=c.texture(im.size,3,im.tobytes());tex.build_mipmaps();textures[name]=tex
   vb=c.buffer(reserve=len(surf.pos)*36,dynamic=True)
   vao=c.vertex_array(p,[(vb,'3f 3f 2f 1f','a','na','uv','selected')],c.buffer(surf.tris))
   self.parts.append((vao,textures[name],vb,surf))
  self.select('Reload')
 def select(self,action):
  animation(action);self.action=action
 def project(self,pts):
  clip=pts@self.vp[:,:3].T+self.vp[:,3]
  ox,oy,w,h=self.rect
  ndc=clip[:,:3]/np.maximum(clip[:,3:],1.e-6)
  return ndc*[w/2,-h/2,1]+[ox+w/2,oy+h/2,0]
 def pick(self,x,y):
  best=1.;result=None
  for _,_,_,s in self.parts:
   a,b,c=self.project(s.current)[s.tris].transpose(1,0,2)
   v=b-a;u=c-a
   det=v[:,0]*u[:,1]-v[:,1]*u[:,0]
   det[abs(det)<1.e-7]=np.nan
   r=((x-a[:,0])*u[:,1]-(y-a[:,1])*u[:,0])/det
   q=((y-a[:,1])*v[:,0]-(x-a[:,0])*v[:,1])/det
   z=a[:,2]+r*v[:,2]+q*u[:,2]
   ok=(r>=0)&(q>=0)&(r+q<=1)&(z>=-1)&(z<best)
   if ok.any():
    j=np.argmin(np.where(ok,z,2.));best=z[j]
    result=int(s.ids[s.tris[j,np.argmax([1-r[j]-q[j],r[j],q[j]])]])
  return result
 def axes(self):
  if not self.selection:return []
  m=self.bones[names[self.selection]]
  if self.raw:
   from positions import parent
   m=m.copy();m[:3,:3]=parent(self.bones,self.selection)[:3,:3]
  xyz=self.project(np.vstack([m[:3,3],m[:3,3]+m[:3,:3].T*2]))
  if not -1<xyz[0,2]<1:return []
  a=xyz[0,:2];lines=[]
  for p in xyz[1:]:
   d=p[:2]-a;d=d/max(1,np.linalg.norm(d))
   lines.append((*a,*(a+d*65)))
  return lines
 def render(self,w,h,t,values,seconds=0):
  c=self.ctx;p=self.prog
  if self.size!=(w,h):
   if self.size:self.ms.release();self.out.release()
   self.ms=c.simple_framebuffer((w,h),components=3,samples=min(4,c.max_samples))
   self.out=c.simple_framebuffer((w,h),components=3)
   self.size=(w,h)
  self.ms.use();c.enable(gl.DEPTH_TEST);c.clear(.095,.14,.175)
  x,y,z,yaw,pitch,roll=values
  rig=np.eye(4);rig[:3,:3]=Rotation.from_euler('ZXY',[yaw,pitch,roll],degrees=True).as_matrix()
  rig[:3,3]=[x,y,z]
  self.origin=animation(self.action)[0][b'Bip01 Looking'][0]
  rig=self.origin@rig@np.linalg.inv(self.origin)
  self.rig=rig
  locks={n:np.linalg.solve(rig,self.origin@rigid(m)) for n,m in getattr(self,"locks",{}).items()}
  self.bones,visible=frame_pose(self.action,t*90,0,self.offsets,self.positions,locks,
                                getattr(self,"preview_channels",None),getattr(self,"links",None))
  self.node_visibility=preview_visibility(PROFILE['preview_clip'],t,self.visibility_modes,self.visibility_parents)
  self.spike_visible=self.node_visibility.get(visibility_target,visible)
  cam=self.bones[b'Camera1st']
  if getattr(self,'held_rig',None) is not None:
   from multiselect import matrix as pose_matrix
   cam=self.origin@pose_matrix(self.held_rig[6:])
  self.camera_local=np.linalg.solve(self.origin,cam)
  if self.first:
   eye=cam[:3,3];fwd=cam[:3,1];fov=self.fov
   vw=min(w,round(h*self.aspect));vh=min(h,round(w/self.aspect))
   self.rect=((w-vw)//2,(h-vh)//2,vw,vh)
   c.viewport=self.rect
  else:
   self.rect=c.viewport=(0,0,w,h)
   yaw,el=self.orbit,self.height
   fwd=np.array([np.sin(yaw)*np.cos(el),np.cos(yaw)*np.cos(el),-np.sin(el)])
   eye=np.array([3,26,109])-self.distance*fwd;fov=47
  right=np.cross(fwd,cam[:3,2] if self.first else [0,0,1]);right/=np.linalg.norm(right)
  view=np.eye(4);view[:3,:3]=[right,np.cross(right,fwd),-fwd];view[:3,3]=-view[:3,:3]@eye
  f=1/np.tan(np.radians(fov/2))
  # The game setting is the reference horizontal angle at 4:3.
  fy=f*4/3 if self.first else f*w/h
  fx=fy*self.rect[3]/self.rect[2]
  proj=np.array([[fx,0,0,0],[0,fy,0,0],[0,0,-1.002,-1.001],[0,0,-1,0]])
  for k,m in [('vp',proj@view),('rig',rig)]:p[k].write(m.T.astype('f4').tobytes())
  self.vp=proj@view@rig
  p['eye'].value=tuple(eye)
  for vao,tex,vb,surf in self.parts:
   if not self.hands and not surf.is_model:continue
   active=self.node_visibility.get(getattr(surf,'parent',None),True)
   vb.write(surf.update(self.bones,self.highlight,active))
   tex.use();vao.render()
  c.copy_framebuffer(self.out,self.ms)
  return Image.frombytes('RGB',(w,h),self.out.read(components=3),'raw','RGB',0,-1)
