#pragma once
// The water surface's waves, and what the water does to light on its way through.
#include "environment.h"
#include "shadow.h"

constexpr sampler waveSampler(filter::linear, mip_filter::linear, address::repeat, max_anisotropy(8));

struct Waves {
    float2 slope;
    float variance;    // of the slope inside the pixel
    float divergence;  // of the slope, per unit
};

// A point on the water surface and how it changes from pixel to pixel.
struct SurfacePoint {
    float2 position, dx, dy;
    float blur;  // waves shorter than about this many units are averaged out
};

inline Waves waveLayer(constant Scene& scene, SurfacePoint p, float tile, float2 heading, float weight) {
    const float2x2 turn = float2x2(float2(heading.x, -heading.y), heading.yx) * (1 / tile);
    const float4 value = float4(scene.waves.sample(waveSampler, turn * p.position, gradient2d(turn * p.dx, turn * p.dy),
                                                      min_lod_clamp(log2(max(p.blur * scene.waves.get_width() / tile, 1.0f)))));
    return {value.xy * turn * tile * weight, max(value.z - dot(value.xy, value.xy), 0.0f) * weight * weight,
            value.w * (2 * M_PI_F / tile) * weight};
}
// Copies of the simulated tile at unrelated sizes and angles hide the repetition.
// Without the shortest waves, whose effect below the surface is lost in that of the others.
inline Waves longWavesAt(constant Scene& scene, SurfacePoint p) {
    const Waves a = waveLayer(scene, p, 1370, float2(0.82f, 0.57f), 1);
    const Waves b = waveLayer(scene, p, 430, float2(0.31f, -0.95f), 0.75f);
    const float s = scene.waveScale;
    return {(a.slope + b.slope) * s, (a.variance + b.variance) * 0.5f * s * s, (a.divergence + b.divergence) * s};
}
inline Waves wavesAt(constant Scene& scene, SurfacePoint p) {
    const Waves l = longWavesAt(scene, p);
    const Waves c = waveLayer(scene, p, 97, float2(-0.64f, 0.77f), 0.5f);
    const float s = scene.waveScale;
    return {l.slope + c.slope * s, l.variance + c.variance * 0.5f * s * s, l.divergence + c.divergence * s};
}

// Length of the view ray inside the water before it reaches a point `depth` below the surface.
// Rays bend towards the vertical at the surface, so distant shallow water stays clear.
inline float waterPath(float3 direction, float depth) {
    const float sineSquared = (1 - direction.z * direction.z) / 1.77f;
    return depth / sqrt(1 - sineSquared);
}

// How a point below the surface is seen and lit.
struct Submerged {
    float2 shift;      // apparent horizontal displacement in units, from refraction at the waves
    half3 sunlight;    // what is left of direct sun, focused by the waves
    half3 skylight;    // what is left of light from above
    half3 toEye;       // what is left of the point's radiance at the surface
    float2 entry;      // where the view ray enters the water
};
// `dx` and `dy` are the changes of `relative` from pixel to pixel.
inline Submerged submerge(constant Scene& scene, float3 eye, float3 relative, float3 dx, float3 dy) {
    const float3 position = eye + relative;
    const float depth = scene.waterHeight - position.z;
    const float3 direction = normalize(relative);
    Submerged result;
    if (eye.z > scene.waterHeight) {
        const float height = eye.z - scene.waterHeight;
        const auto change = [&](float3 d) { return (relative.xy * d.z - d.xy * relative.z) * (height / square(relative.z)); };
        const SurfacePoint entry = {eye.xy - relative.xy * (height / relative.z), change(dx), change(dy), 3};
        result.entry = entry.position;
        result.shift = longWavesAt(scene, entry).slope * min(depth, 200.0f) * 0.25f;
        // Water gets murkier with depth, which hides where the map's submerged walls end.
        result.toEye = half3(exp(-scene.waterExtinction * waterPath(direction, depth) * (1 + depth / 128)));
    } else {
        result.entry = eye.xy;
        result.shift = 0;
        result.toEye = half3(exp(-scene.waterExtinction * length(relative)));
    }
    const float3 sun = scene.sunDirection;
    const float3 bent = normalize(float3(sun.xy / 1.33f, sqrt(max(1 - dot(sun.xy, sun.xy) / 1.77f, 0.05f))));
    const float2 lean = bent.xy / bent.z;
    const SurfacePoint above = {position.xy + lean * depth, dx.xy - lean * dx.z, dy.xy - lean * dy.z, 4 + 0.02f * depth};
    // Light through a patch of surface spreads or gathers with the patch's curvature.
    const float focus = 1 + 0.25f * min(depth, 160.0f) * longWavesAt(scene, above).divergence;
    const float caustic = 0.85f / (abs(focus) + 0.25f);
    result.sunlight = half3(exp(-scene.waterExtinction * (depth / bent.z)) * mix(1, caustic, saturate(depth / 24)));
    result.skylight = half3(exp(-scene.waterExtinction * depth));
    return result;
}

// Averaged over waves too small to see, grazing reflection is weaker than on a flat mirror (Bruneton,
// Neyret and Holzschuch 2010).
inline half waterFresnel(half nDotV, half slopeDeviation) {
    return 0.02h + 0.98h * pow(1 - nDotV, 5 * exp(-2.69h * slopeDeviation)) / (1 + 22.7h * pow(slopeDeviation, 1.5h));
}
// For where the waves themselves are not at hand.
constant half kTypicalSlope = 0.03h;

// Seen from below, where rays flatter than the critical angle do not get out at all.
inline half waterFresnelBelow(half nDotV) {
    const half sineSquared = 1.77h * (1 - nDotV * nDotV);
    return sineSquared >= 1 ? 1.0h : waterFresnel(sqrt(1 - sineSquared), 0);
}

// Depth in units at which the surface has fully faded in.
constant float kShoreDepth = 5;

// What water of unlimited depth looks like below the point `entry` on its surface.
inline half3 deepWater(constant Scene& scene, float2 entry, half3 skyIrradiance) {
    const half sun = half(blurredSunVisibility(scene, float3(entry, scene.waterHeight)) * max(scene.sunDirection.z, 0.0f));
    return half3(scene.waterColor) * (skyIrradiance + half3(scene.sunRadiance) * sun);
}
inline half3 openSkyIrradiance(constant Scene& scene) { return evaluateIrradiance(scene.probes[0], float3(0, 0, 1)); }
