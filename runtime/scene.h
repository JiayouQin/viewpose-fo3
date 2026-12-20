// Camera-space VPC3 playback on the live Fallout 3 first-person graph.
// Controller updates run after native animation, before child world transforms.
#ifndef VIEWPOSE_SCENE_H
#define VIEWPOSE_SCENE_H

typedef void* (__attribute__((thiscall)) *AsNode)(void*);
/* Resolve a fresh graph every frame. Cached identities are compared only,
 * never dereferenced. The engine can replace a subtree while changing items. */
typedef struct {
    void *id;
    float *local;
    uint32_t *flags;
} VPBinding;

typedef struct {
    void *id;
    float before[12], after[12];
    int oldHidden, hidden;
} VPWrite;

typedef struct {
    uint32_t count;
    VPWrite writes[128];
} VPHistory;

static void vpUndoNode(VPHistory *history, VPBinding node) {
    for (uint32_t j=0; j<history->count; ++j) {
        VPWrite *old=history->writes+j;
        if (!old->id || old->id!=node.id) continue;
        if (!memcmp(node.local,old->after,9*sizeof(float)))
            memcpy(node.local,old->before,9*sizeof(float));
        if (!memcmp(node.local+9,old->after+9,3*sizeof(float)))
            memcpy(node.local+9,old->before+9,3*sizeof(float));
        if (old->hidden>=0 && (int)(*node.flags&1)==old->hidden)
            *node.flags=(*node.flags&~1u)|(unsigned)old->oldHidden;
        old->id=NULL;
        return;
    }
}

static bool vpApply(const VPClip *clip, VPHistory *history, VPBinding *nodes, float t) {
    if (!clip || !clip->samples || !(t>=0 && t<=1)) return false;
    for (uint32_t j=0; j<clip->count; ++j)
        if (!nodes[j].id || !nodes[j].local || !nodes[j].flags) return false;
    float poses[128][12];
    int visible[128];
    vpSample(clip,t,poses,visible);
    for (uint32_t j=0; j<clip->count; ++j) {
        VPBinding n=nodes[j];
        VPWrite *w=&history->writes[j];
        w->id=n.id;
        memcpy(w->before,n.local,sizeof w->before);
        memcpy(w->after,poses[j],sizeof w->after);
        memcpy(n.local,w->after,sizeof w->after);
        w->oldHidden=(int)(*n.flags&1);
        w->hidden=visible[j]<0 ? -1 : !visible[j];
        if (w->hidden>=0) *n.flags=(*n.flags&~1u)|(uint32_t)w->hidden;
    }
    history->count=clip->count;
    return true;
}

typedef struct {
    VPBinding node[128];
    unsigned char rank[128];
    unsigned char depth[128];
    bool tied[128];
    int budget;
    const VPClip *source;
} Bindings;
static VPHistory history;

static const char *parentName(void *p) {
    void *parent=PTR(p,0x18);
    const char *name=parent ? PTR(parent,8) : NULL;
    return name && name[0] ? name : "<unnamed>";
}
// Fallout may rename or remove the outer NIF node when equipping a model.
// Prefer a unique direct match. Otherwise use the live branch and node name.
// The exporter names NiNodes only. A geometry with the same name is not a bone.
static unsigned matchRank(void *p, int depth, const char *want) {
    if (!strcmp(parentName(p),want)) return 4;
    bool model=false;
    for (int i=0;i<depth;++i) {
        const char *name=parentName(p);
        if (!strcmp(name,want)) return 3;
        if (!strcmp(name,"Weapon")) model=true;
        p=PTR(p,0x18);
    }
    return model ? 2 : 1;
}

static void walk(void *p, int depth, Bindings *b) {
    if (!p || depth>48 || --b->budget<0) return;
    if (!((AsNode)PTR(PTR(p,0),12))(p)) return;
    if (depth>0) {
        VPBinding n={p, (float*)((char*)p+0x34), &I(p,0x30)};
        vpUndoNode(&history,n);
        const char *name=PTR(p,8);
        if (b->source && name && name[0]) {
            const VPClip *active=b->source;
            for (U i=0; i<active->count; ++i) {
                if (strcmp(name,active->names[i].name)) continue;
                unsigned rank=matchRank(p,depth,active->names[i].parent);
                if (rank>b->rank[i]) {
                    b->rank[i]=(unsigned char)rank;
                    b->depth[i]=(unsigned char)depth;
                    b->node[i]=n;
                    b->tied[i]=false;
                } else if (rank==b->rank[i]) b->tied[i]=true;
                break;
            }
        }
    }
    void **list=PTR(p,0xa0);
    uint16_t count=AT(uint16_t,p,0xa6);
    if (!list || count>512 || count>AT(uint16_t,p,0xa4)) return;
    for (int i=0; i<count; ++i)
        if (list[i] && PTR(list[i],0x18)==p) walk(list[i],depth+1,b);
}

static float *sceneCameraLocal(void *root){
 if(!root)return NULL;
 void *looking=PTR(root,0x18);
 if(!looking||!PTR(root,0))return NULL;
 void **list=PTR(looking,0xa0);
 uint16_t count=AT(uint16_t,looking,0xa6);
 if(!list||count>AT(uint16_t,looking,0xa4)||count>512)return NULL;
 void *cam=NULL;
 for(int i=0;i<count;i++){
  void *n=list[i];if(!n||PTR(n,0x18)!=looking)continue;
  const char *name=PTR(n,8);
  if(name&&!strcmp(name,"Camera1st")){cam=n;break;}
 }
 if(!cam)return NULL;
 float *camera=(float*)((char*)cam+0x34);
 for(int i=0;i<12;i++)if(!isfinite(camera[i]))return NULL;
 return camera;
}
static bool nodeWorld(void *p,void *root,float *result,float *size){
 void *chain[49];
 int n=0;
 while(p&&n<49){
  chain[n++]=p;if(p==root)break;
  p=PTR(p,0x18);
 }
 if(p!=root||!n||chain[n-1]!=root)return false;
 float world[12]={1,0,0,0,1,0,0,0,1},scale=1;
 while(n){
  p=chain[--n];
  float *m=(float*)((char*)p+0x34),out[12];
  for(int r=0;r<3;r++){
   float *a=world+3*r;
   for(int c=0;c<3;c++)out[3*r+c]=a[0]*m[c]+a[1]*m[3+c]+a[2]*m[6+c];
   out[9+r]=world[9+r]+scale*(a[0]*m[9]+a[1]*m[10]+a[2]*m[11]);
  }
  memcpy(world,out,sizeof world);
  float s=AT(float,p,0x64);
  if(s>0)scale*=s;
 }
 if(!(scale>1e-6f&&isfinite(scale)))return false;
 memcpy(result,world,48);*size=scale;return true;
}
static void composeRig(float *out,const float *parent,const float *local){
 for(int r=0;r<3;r++){
  const float *a=parent+3*r;
  for(int c=0;c<3;c++)out[3*r+c]=a[0]*local[c]+a[1]*local[3+c]+a[2]*local[6+c];
  out[9+r]=parent[9+r]+a[0]*local[9]+a[1]*local[10]+a[2]*local[11];
 }
}
static bool invertBranch(float *dst,const float *m) {
    for (int i=0;i<3;i++) {
        const float *a=m+3*((i+1)%3),*b=m+3*((i+2)%3);
        dst[i]=a[1]*b[2]-a[2]*b[1];
        dst[i+3]=a[2]*b[0]-a[0]*b[2];
        dst[i+6]=a[0]*b[1]-a[1]*b[0];
    }
    float det=m[0]*dst[0]+m[1]*dst[3]+m[2]*dst[6];
    if (!isfinite(det) || fabsf(det)<1.e-5f) return false;
    for (int i=0;i<9;i++) dst[i]/=det;
    for (int i=0;i<3;i++) dst[i+9]=-(dst[i*3]*m[9]+dst[i*3+1]*m[10]+dst[i*3+2]*m[11]);
    return true;
}

// Resolve parents first, including unkeyed wrappers and renamed mesh nodes.
static bool applyCameraClip(void *root, Bindings *graph, float t) {
    const VPClip *source=graph->source;
    const float *cam=sceneCameraLocal(root);
    if (!cam || graph->budget<0) return false;
    for (U j=0;j<source->count;j++) if (graph->tied[j]) return false;
    if (!vpApply(source,&history,graph->node,t)) return false;
    static const float identity[12]={1,0,0,0,1,0,0,0,1};
    for (int d=1;d<=48;d++) for (U j=0;j<source->count;j++) {
        if (graph->depth[j]!=d) continue;
        VPBinding n=graph->node[j];
        float parent[12],inv[12],world[12],local[12],scale=1;
        if (d==1) memcpy(parent,identity,sizeof parent);
        else {
            void *p=PTR(n.id,0x18),*top=p;
            for (int k=2;k<d && top;k++) top=PTR(top,0x18);
            if (!top || PTR(top,0x18)!=root || !nodeWorld(p,top,parent,&scale)) goto cancel;
        }
        if (!invertBranch(inv,parent)) goto cancel;
        composeRig(world,cam,history.writes[j].after);
        composeRig(local,inv,world);
        for (int k=9;k<12;k++) local[k]/=scale;
        for (int k=0;k<12;k++) if (!isfinite(local[k]) || fabsf(local[k])>1024) goto cancel;
        memcpy(n.local,local,sizeof local);
        memcpy(history.writes[j].after,local,sizeof local);
    }
    return true;
cancel:
    for (U j=0;j<source->count;j++) vpUndoNode(&history,graph->node[j]);
    history.count=0;
    return false;
}

static void renderClip(void *root, const VPClip *clip, float phase) {
    if (!clip && !history.count) return;
    Bindings graph={.budget=2048,.source=clip};
    walk(root,0,&graph);
    history.count=0;
    if (clip) applyCameraClip(root,&graph,phase);
}
#endif
