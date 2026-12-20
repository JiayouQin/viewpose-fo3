// FOSE, Fallout 3 1.7.0.3 Win32 only. The only edits are reversible
// first-person scene transforms and visibility during a rifle reload.
#include <windows.h>
#include "clip.h"
#include "clock.h"

typedef uint32_t U;
typedef struct {
    U version,runtime,editorVersion,editor;
    void *reg,*opcode;
    void *(*query)(U);
    U (*handle)(void);
} API;
typedef struct { U version; const char *name; U build; } Info;
#define AT(t,p,o) (*(t*)((unsigned char*)(p)+(o)))
#define PTR(p,o) AT(void*,p,o)
#define B(p,o) AT(unsigned char,p,o)
#define I(p,o) AT(U,p,o)
#include "scene.h"

#define CLIPS "Data\\FOSE\\Plugins\\ViewPoseClips\\Fallout3.esm\\00080B\\"
enum { rifleID=0x00080B, runtime=0x01070030 };
extern bool vpAttach(void *root);
static VPClip partial,empty;
static CRITICAL_SECTION sceneLock;
static void *boundRoot;
static struct {
    VPItemClock clock;
    void *anim;
    int rounds,prior;
    uint64_t riseUs;
    bool known,fromEmpty;
} playback;

static bool vpReloadPhase(const char *seq, bool playing, float start, float end,
                          float now, float *phase) {
    if (!seq || !playing || !isfinite(start) || !isfinite(end) || !(end>start) ||
        !(now >= start && now <= end)) return false;
    const char *base = seq;
    for (const char *p = seq; *p; ++p) if (*p=='/' || *p=='\\') base=p+1;
    /* A sequence name can also be a KF filename with a rig prefix. */
    if (*base=='1' || *base=='2') {
        if (!base[1] || (base[1]|32)!='h' || !base[2]) return false;
        base+=3;
    }
    for (const char *word="reload"; *word; ++word, ++base)
        if ((*base|32)!=*word) return false;
    if ((*base|32)>='a' && (*base|32)<='z') ++base;
    if (*base && *base!='_' &&
        !(*base=='.' && (base[1]|32)=='k' && (base[2]|32)=='f' && !base[3])) return false;
    *phase=(now-start)/(end-start);
    return true;
}

static bool reloadTime(void *anim,float *t) {
    if (!anim) return false;
    // AnimData::animSequence[kSequence_Weapon]. No animation group number.
    void *seq=PTR(anim,0xe0+4*4);
    return seq && vpReloadPhase(PTR(seq,8),I(seq,0x44)!=0,AT(float,seq,0x2c),
                                AT(float,seq,0x30),AT(float,seq,0x3c),t);
}

static uint64_t itemNowUs(void) {
    static LARGE_INTEGER frequency;
    LARGE_INTEGER count;
    if (!frequency.QuadPart) QueryPerformanceFrequency(&frequency);
    if (!frequency.QuadPart || !QueryPerformanceCounter(&count)) return 1000ULL*GetTickCount();
    return vpCounterUs(count.QuadPart,frequency.QuadPart);
}

static bool readable(const void *p,size_t bytes) {
    MEMORY_BASIC_INFORMATION info;
    if (!p || (uintptr_t)p%4 || VirtualQuery(p,&info,sizeof info)!=sizeof info ||
        info.State!=MEM_COMMIT || (info.Protect&(PAGE_GUARD|PAGE_NOACCESS))) return false;
    return (info.Protect&(PAGE_READWRITE|PAGE_WRITECOPY|PAGE_EXECUTE_READWRITE|
                         PAGE_EXECUTE_WRITECOPY|PAGE_READONLY|PAGE_EXECUTE_READ)) &&
           bytes<=info.RegionSize-((uintptr_t)p-(uintptr_t)info.BaseAddress);
}
// Shared read-only sample of the active first-person count.
static int loadedRounds(void *pc) {
    // Fallout 3 1.7.0.3, MiddleHighProcess::ammoInfo.
    void *proc=PTR(pc,0x60);
    if (!proc || I(proc,0x28)>1) return -1;
    void *info=PTR(proc,0x118);
    if (!readable(info,12)) return -1;
    void *type=PTR(info,8);
    if (!readable(type,16) || B(type,4)!=0x29 || I(info,4)>255) return -1;
    return (int)I(info,4);
}

static void resetPlayback(void) {
    memset(&playback,0,sizeof playback);
}

// Sample once at the reload edge. Ammo can change just before or after
// the native sequence starts, including a final debit on the same update.
static const VPClip *advance(void *pc,void *anim,float *phase) {
    if (anim!=playback.anim) {
        resetPlayback();
        playback.anim=anim;
    }
    if (!anim) return NULL;
    uint64_t now=itemNowUs();
    int rounds=loadedRounds(pc);
    bool native=reloadTime(anim,phase);
    unsigned group=B(anim,0x54);
    VPItemClock *clock=&playback.clock;
    bool begin=native && ((!clock->nativeActive && !clock->running) ||
                          (*phase<.25f && clock->lastPhase>.55f));
    if (begin) {
        int start=playback.known ? playback.rounds : rounds;
        if (playback.riseUs && now-playback.riseUs<=100000 && rounds==playback.rounds)
            start=playback.prior;
        playback.fromEmpty=rounds==0 || start==0;
    }
    if (native || (playback.known && rounds>=0 && rounds<playback.rounds)) {
        playback.riseUs=0;
    } else if (playback.known && rounds>playback.rounds) {
        playback.riseUs=now;
        playback.prior=playback.rounds;
    }
    if (rounds>=0) {
        playback.known=true;
        playback.rounds=rounds;
    }
    const VPClip *clip=playback.fromEmpty ? &empty : &partial;
    return vpTimedPhase(clock,clip->durationMs,now,native,*phase,group,phase) ? clip : NULL;
}

// Find the private node inserted by the sample installer. Never attach
// to a stock controller, a third-person rig, or a nonplayer character.
static void *control(void *pc, void **anim) {
    if (!pc) return NULL;
    void *proc=PTR(pc,0x60), *biped=PTR(pc,0x5e8), *root=PTR(pc,0x5f0);
    if (!proc || I(proc,0x28)>1 || !biped || !B(biped,12) || !root) return NULL;
    void *item=PTR(biped,0x2c+5*16);
    if (!item || B(item,4)!=0x28 || I(item,12)!=rifleID ||
        B(pc,0x5a8) || B(pc,0x5a9)) return NULL;
    *anim=PTR(pc,0x5ec);
    if (!*anim || B(*anim,0x50)==167) return NULL; // Pip-Boy
    void *node=PTR(biped,16);
    for (int depth=0;node && node!=root && depth<28;depth++,node=PTR(node,0x18)) {
        const char *name=PTR(node,8);
        if (name && !strcmp(name,"FWEViewPose")) return node;
    }
    return NULL;
}

static bool enterScene(void) {
    if (!TryEnterCriticalSection(&sceneLock)) return false;
    if (sceneLock.RecursionCount==1) return true;
    LeaveCriticalSection(&sceneLock);
    return false;
}

void vpSceneUpdate(void *root) {
    if (!enterScene()) return;
    if (root==boundRoot) {
        void *pc=PTR(0x0107a104,0), *anim=NULL;
        if (control(pc,&anim)!=root) anim=NULL;
        float phase=0;
        const VPClip *source=advance(pc,anim,&phase);
        // Undo the last writes even when the item changed mid-reload.
        renderClip(root,source,phase);
    }
    LeaveCriticalSection(&sceneLock);
}

static void CALLBACK tick(HWND hwnd,UINT msg,UINT_PTR timer,DWORD now) {
    (void)hwnd; (void)msg; (void)timer; (void)now;
    HWND active=GetActiveWindow();
    if (!active || active!=GetForegroundWindow() || IsIconic(active) || !enterScene()) return;
    void *anim=NULL;
    void *root=control(PTR(0x0107a104,0),&anim);
    if (!root) {
        resetPlayback();
    } else if (!PTR(root,0x0c) && vpAttach(root)) {
        boundRoot=root;
        history.count=0;
        resetPlayback();
    }
    LeaveCriticalSection(&sceneLock);
}

typedef struct { const char *sender; U type,bytes; void *data; } Message;
typedef struct {
    U version;
    bool (*listen)(U,const char *,void (*)(Message *));
} Messaging;

static void lifecycle(Message *message) {
    enum { exitToMenu=2, loadGame=3, beforeLoad=6, afterLoad=8, newGame=14 };
    if (!message) return;
    switch (message->type) {
    case exitToMenu: case loadGame: case beforeLoad: case afterLoad: case newGame:
        EnterCriticalSection(&sceneLock);
        resetPlayback();
        LeaveCriticalSection(&sceneLock);
        break;
    }
}

__declspec(dllexport) bool FOSEPlugin_Query(API *api,Info *info) {
    info->version=1;
    info->name="ViewPose";
    info->build=1;
    return !api->editor && api->runtime==runtime;
}

__declspec(dllexport) bool FOSEPlugin_Load(API *api) {
    if (api->editor || api->runtime!=runtime) return false;
    if (!vpRead(&partial,CLIPS "Reload.vpc") || !vpRead(&empty,CLIPS "ReloadEmpty.vpc")) {
        vpClear(&partial);
        vpClear(&empty);
        return false;
    }
    InitializeCriticalSection(&sceneLock);
    if (!SetTimer(NULL,0,10,tick)) {
        DeleteCriticalSection(&sceneLock);
        vpClear(&partial);
        vpClear(&empty);
        return false;
    }
    enum { messagingInterface=4 };
    Messaging *events=api->query ? api->query(messagingInterface) : NULL;
    if (events && events->version && events->listen && api->handle)
        events->listen(api->handle(),"FOSE",lifecycle);
    return true;
}
