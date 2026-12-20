#ifndef VIEWPOSE_CLIP_H
#define VIEWPOSE_CLIP_H

/* VPC3 uses a millisecond clock and poses relative to Camera1st. */
#include <float.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { char name[96], parent[96]; } VPName;
typedef struct { float time; uint32_t node, visible; } VPVisibility;
typedef struct {
    uint32_t count, frames, events, durationMs;
    VPName names[128];
    VPVisibility visibility[128];
    float *samples;
} VPClip;

static void vpClear(VPClip *c) {
    if (!c) return;
    free(c->samples);
    memset(c, 0, sizeof *c);
}

/* Decode the little-endian wire representation independently of host padding. */
static uint32_t vpWord(const unsigned char *p) {
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 |
           (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static float vpFloat(const unsigned char *p) {
    uint32_t bits = vpWord(p);
    float value;
    memcpy(&value, &bits, sizeof bits);
    return value;
}

static bool vpReadNames(FILE *f, VPClip *c) {
    int parent[128];
    for (uint32_t i = 0; i < c->count; ++i) {
        VPName *n = c->names + i;
        if (fread(n->name, 1, 96, f) != 96 || fread(n->parent, 1, 96, f) != 96 ||
            !n->name[0] || !memchr(n->name, 0, 96) ||
            !n->parent[0] || !memchr(n->parent, 0, 96)) return false;
        for (uint32_t j = 0; j < i; ++j)
            if (!strcmp(n->name, c->names[j].name)) return false;
    }
    /* A parent can be an unanimated scene object. Internal chains must end
     * at one of those objects, even when the file lists children first. */
    for (uint32_t i = 0; i < c->count; ++i) {
        parent[i] = -1;
        for (uint32_t j = 0; j < c->count; ++j)
            if (!strcmp(c->names[i].parent, c->names[j].name)) parent[i] = (int)j;
    }
    for (uint32_t i = 0; i < c->count; ++i) {
        int p = (int)i;
        for (uint32_t k = 0; k < c->count && p >= 0; ++k) p = parent[p];
        if (p >= 0) return false;
    }
    return true;
}

static bool vpDecode(FILE *f, VPClip *c) {
    unsigned char buf[4 * (1 + 7 * 128)];
    if (sizeof(float) != 4 || FLT_RADIX != 2 || FLT_MANT_DIG != 24 ||
        fread(buf, 1, 20, f) != 20 || memcmp(buf, "VPC3", 4)) return false;
    c->count = vpWord(buf + 4);
    c->frames = vpWord(buf + 8);
    c->events = vpWord(buf + 12);
    c->durationMs = vpWord(buf + 16);
    if (!c->durationMs) return false;
    if (!c->count || c->count > 128 || c->frames < 2 || c->frames > 1024 ||
        c->events > 128 || !vpReadNames(f, c)) return false;

    for (uint32_t i = 0; i < c->events; ++i) {
        if (fread(buf, 1, 12, f) != 12) return false;
        VPVisibility e = {vpFloat(buf), vpWord(buf + 4), vpWord(buf + 8)};
        if (!(e.time >= 0 && e.time <= 1) || e.node >= c->count || e.visible > 1)
            return false;
        /* Events may be grouped by node. Preserve file order for ties. */
        uint32_t j = i;
        while (j && c->visibility[j - 1].time > e.time) {
            c->visibility[j] = c->visibility[j - 1];
            --j;
        }
        c->visibility[j] = e;
    }

    size_t width = 1 + 7 * c->count;
    c->samples = malloc(c->frames * width * sizeof(float));
    if (!c->samples) return false;
    float previous = -1;
    for (uint32_t i = 0; i < c->frames; ++i) {
        if (fread(buf, 4, width, f) != width) return false;
        float *row = c->samples + i * width;
        for (size_t k = 0; k < width; ++k) {
            row[k] = vpFloat(buf + 4*k);
            if (!isfinite(row[k])) return false;
        }
        if (row[0] <= previous || (!i && row[0] != 0) || row[0] > 1) return false;
        previous = row[0];
        for (uint32_t j = 0; j < c->count; ++j) {
            float *q = row + 4 + 7*j;
            double n = 0;
            for (int k = 0; k < 4; ++k) n += (double)q[k] * q[k];
            if (fabs(n - 1) > .001) return false;
            double inv = 1 / sqrt(n);
            for (int k = 0; k < 4; ++k) q[k] = (float)(q[k] * inv);
        }
    }
    return previous == 1 && fgetc(f) == EOF && !ferror(f);
}

static bool vpRead(VPClip *out, const char *path) {
    if (!out || !path) return false;
    FILE *f = fopen(path, "rb");
    if (!f) return false;
    VPClip next = {0};
    bool ok = vpDecode(f, &next);
    if (fclose(f) || !ok) {
        vpClear(&next);
        return false;
    }
    vpClear(out);
    *out = next;
    return true;
}

/* XYZ, XYZW -> row-major rotation followed by translation. Normalizing the
 * blended quaternion also removes the common sine denominator of SLERP. */
static void vpMatrix(const float *a, const float *b, double u, float *m) {
    double dot = 0;
    for (int k = 3; k < 7; ++k) dot += (double)a[k] * b[k];
    double l = 1-u, r = u;
    if (fabs(dot) < .999999) {
        double theta = acos(fabs(dot));
        l = sin((1-u)*theta);
        r = sin(u*theta);
    }
    if (dot < 0) r = -r;
    double x = l*a[3]+r*b[3], y = l*a[4]+r*b[4];
    double z = l*a[5]+r*b[5], w = l*a[6]+r*b[6];
    double s = 2/(x*x+y*y+z*z+w*w);
    m[0] = 1-s*(y*y+z*z); m[1] = s*(x*y-z*w);   m[2] = s*(x*z+y*w);
    m[3] = s*(x*y+z*w);   m[4] = 1-s*(x*x+z*z); m[5] = s*(y*z-x*w);
    m[6] = s*(x*z-y*w);   m[7] = s*(y*z+x*w);   m[8] = 1-s*(x*x+y*y);
    for (int k = 0; k < 3; ++k) m[9+k] = (float)((1-u)*a[k]+u*b[k]);
}

static void vpSample(const VPClip *c, float t, float poses[128][12], int visible[128]) {
    for (int i = 0; i < 128; ++i) visible[i] = -1;
    if (!c || !c->samples || !isfinite(t)) return;
    if (t < 0) t = 0;
    if (t > 1) t = 1;
    for (uint32_t i = 0; i < c->events && c->visibility[i].time <= t; ++i)
        visible[c->visibility[i].node] = (int)c->visibility[i].visible;

    size_t width = 1 + 7 * c->count, lo = 0, hi = c->frames-1;
    while (hi-lo > 1) {
        size_t mid = (lo+hi)/2;
        if (c->samples[mid*width] <= t) lo = mid;
        else hi = mid;
    }
    const float *a = c->samples + lo*width, *b = c->samples + hi*width;
    double u = ((double)t-a[0]) / ((double)b[0]-a[0]);
    for (uint32_t i = 0; i < c->count; ++i)
        vpMatrix(a+1+7*i, b+1+7*i, u, poses[i]);
}
#endif
