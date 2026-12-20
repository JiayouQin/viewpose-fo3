// A transient scene controller belonging only to the FWEViewPose node.
// Fallout 3 1.7.0.3 NiTimeController interface. No persistent scene state.
#include <windows.h>
#include <float.h>
#include <new>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

extern "C" void vpSceneUpdate(void *node);

namespace {
struct Type { const char *name; const Type *parent; };
const Type type = {"ViewPoseItemController", nullptr};
struct ClipController {
    volatile LONG refs = 1;
    uint16_t flags = 0x0c, pad = 0;
    float frequency=1, phase=0, low=0, high=FLT_MAX;
    float startTime=-FLT_MAX, last=-FLT_MAX, weighted=0, scaled=0;
    void *target;
    void *next=nullptr;
    explicit ClipController(void *root): target(root) {}

    // MSVC x86 NiRefObject has one deleting destructor and DeleteThis.
    // Keep the C++ destructor nonvirtual so MinGW emits exactly one entry.
    virtual void *Destroy(unsigned del) {
        this->~ClipController();
        if (del&1) HeapFree(GetProcessHeap(),0,this);
        return nullptr;
    }
    virtual void DeleteThis() { Destroy(1); }
    virtual const Type *GetRTTI() const { return &type; }
    virtual void *IsNiNode() const { return nullptr; }
    virtual void *IsFadeNode() const { return nullptr; }
    virtual void *IsMultiBoundNode() const { return nullptr; }
    virtual void *IsGeometry() const { return nullptr; }
    virtual void *IsTriBasedGeometry() const { return nullptr; }
    virtual void *IsTriStrips() const { return nullptr; }
    virtual void *IsTriShape() const { return nullptr; }
    virtual void *IsSegmentedTriShape() const { return nullptr; }
    virtual void *IsResizableTriShape() const { return nullptr; }
    virtual void *IsParticlesGeom() const { return nullptr; }
    virtual void *IsLinesGeom() const { return nullptr; }
    virtual void *IsBhkNiCollisionObject() const { return nullptr; }
    virtual void *IsBhkBlendCollisionObject() const { return nullptr; }
    virtual void *IsBhkRigidBody() const { return nullptr; }
    virtual void *IsBhkLimitedHingeConstraint() const { return nullptr; }
    virtual void *CreateClone(void *) { return nullptr; }
    virtual void LoadBinary(void *) {}
    virtual void LinkObject(void *) {}
    virtual bool RegisterStreamables(void *) { return false; }
    virtual void SaveBinary(void *) {}
    virtual bool IsEqual(void *other) const { return this==other; }
    virtual void GetViewerStrings(void *) {}
    virtual void AddViewerStrings(void *) {}
    virtual void ProcessClone(void *) {}
    virtual void PostLinkObject(void *) {}
    virtual bool StreamCanSkip() const { return true; }
    virtual const Type *GetStreamableRTTI() const { return nullptr; }
    virtual void SetBound(void *) {}
    virtual unsigned GetBlockAllocationSize() const { return 0; }
    virtual void *GetGroup() const { return nullptr; }
    virtual void SetGroup(void *) {}
    virtual void *IsControllerManager() const { return nullptr; }

    virtual void Start(float t) { flags|=8; startTime=t; }
    virtual void Stop() { flags&=~8u; }
    virtual void Update(float t) {
        last=t;
        if (target && (flags&8)) vpSceneUpdate(target);
    }
    virtual void SetTarget(void *node) { target=node; }
    virtual bool IsTransformController() const { return true; }
    virtual bool IsVertexController() const { return false; }
    virtual float ComputeScaledTime(float t) { return t; }
    virtual void OnPreDisplay() {}
    virtual bool TargetIsRequiredType() const { return true; }
    virtual void GuaranteeTimeRange(float,float) {}
};
static_assert(sizeof(void*)==4 && sizeof(ClipController)==0x34,"Fallout 3 Win32 controller layout");
}

// Attach only to the dedicated node created by this mod. Ownership of the
// single reference passes to that node. Its lifetime follows the rig.
extern "C" bool vpAttach(void *root) {
    auto *base=static_cast<unsigned char *>(root);
    const char *name=*reinterpret_cast<const char **>(base+8);
    if (!name || strcmp(name,"FWEViewPose")!=0) return false;
    auto **controller=reinterpret_cast<ClipController **>(base+12);
    if (*controller) return false;
    void *mem=HeapAlloc(GetProcessHeap(),0,sizeof(ClipController));
    if (!mem) return false;
    *controller=new(mem) ClipController(root);
    *reinterpret_cast<uint32_t *>(base+0x30)|=0x08u; // selective controller updates
    return true;
}
