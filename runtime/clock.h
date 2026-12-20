#ifndef VIEWPOSE_CLOCK_H
#define VIEWPOSE_CLOCK_H

#include <stdbool.h>
#include <stdint.h>

/* The game can select 24-bit x87 precision even for double expressions.
 * Avoid rounding the absolute performance counter to a float-sized clock.
 * Split at whole seconds so the microsecond conversion cannot multiply
 * the full uptime by a million. */
static inline uint64_t vpCounterUs(uint64_t count, uint64_t hz) {
    return (count/hz)*1000000u + (count%hz)*1000000u/hz;
}

/* On a timed clip the native sequence is a trigger. After the trigger only
 * elapsed time drives the animation, including its return through idle. */
typedef struct {
    uint64_t lastUs, elapsedUs;
    float lastPhase;
    unsigned group;
    bool nativeActive, running;
} VPItemClock;

static bool vpTimedPhase(VPItemClock *c, uint32_t durationMs, uint64_t nowUs,
                         bool native, float phase, unsigned group, float *out) {
    bool idle = group == 0 || group == 255 || (group >= 17 && group <= 22);
    // A shot can start while the previous sequence is still blending out.
    bool shot = group >= 26 && group <= 79;
    bool restart = native && phase < .25f && c->lastPhase > .55f;
    bool begin = native && !shot && ((!c->nativeActive && !c->running) || restart);
    c->nativeActive = native && !shot;
    if (native) c->lastPhase = phase;
    if (begin) {
        c->running = true;
        c->lastUs = nowUs;
        c->elapsedUs = 0;
        c->group = group;
    }
    if (!c->running) return false;
    if (shot || (!native && !idle && group != c->group)) {
        c->running = false;
        return false;
    }
    if (native && !idle) c->group = group;
    uint64_t dt = nowUs - c->lastUs;
    c->lastUs = nowUs;
    // Do not advance through long gaps in first-person scene callbacks.
    if (dt <= 250000u) c->elapsedUs += dt;
    uint64_t durationUs = durationMs * 1000ULL;
    if (c->elapsedUs >= durationUs) {
        // A short authored clip can end before the native reload lets go
        // of the player's arms. Hold the final pose until the action ends.
        if (native && (idle || (group >= 142 && group <= 166))) {
            *out = 1.f;
            return true;
        }
        c->running = false;
        return false;
    }
    *out = (float)c->elapsedUs / (float)durationUs;
    return true;
}
#endif
