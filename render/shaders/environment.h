#pragma once
#include "common.h"

inline half3 evaluateIrradiance(constant Probe& probe, float3 n) {
    constant float4* c = probe.irradiance;
    const float3 e = c[0].rgb + c[1].rgb * n.y + c[2].rgb * n.z + c[3].rgb * n.x + c[4].rgb * n.x * n.y +
                     c[5].rgb * n.y * n.z + c[6].rgb * (3 * n.z * n.z - 1) + c[7].rgb * n.x * n.z +
                     c[8].rgb * (n.x * n.x - n.y * n.y);
    return half3(max(e, 0));
}
// First-order version, luminance only.
inline half irradianceLuminance(constant Probe& probe, float3 n) {
    constant float4* c = probe.irradiance;
    return half(max(c[0].w + c[1].w * n.y + c[2].w * n.z + c[3].w * n.x, 1e-4f));
}

struct Reflection {
    half3 radiance;
    half irradiance;  // luminance of what the same probes say arrives along the normal
};

inline half3 sampleProbeCube(constant Scene& scene, uint index, float3 direction, half roughness) {
    return scene.probeCubes.sample(cubeSampler, direction, index, level(roughness * (kProbeMipCount - 1))).rgb;
}

// 1 inside the probe's box, falling to 0 around it.
inline half probeWeight(constant Probe& probe, float3 position) {
    const float3 outside = max(max(probe.boxMin - position, position - probe.boxMax), 0);
    // Most candidates are out of reach, so that comes first.
    if (any(outside >= probe.fade)) return 0;
    return half(saturate(1 - length(outside) / probe.fade));
}

// Direction from the probe centre to where the ray leaves the probe's box.
inline float3 parallaxDirection(constant Probe& probe, float3 position, float3 direction) {
    const float3 inverse = 1 / select(direction, float3(1e-6f), abs(direction) < 1e-6f);
    const float3 exits = max((probe.boxMin - position) * inverse, (probe.boxMax - position) * inverse);
    const float t = max(min3(exits.x, exits.y, exits.z), 0.0f);
    return position + direction * t - probe.position;
}

// Blends the draw's probe candidates, smallest box first, and lets the sky fill what is left.
inline Reflection sampleReflection(constant Scene& scene, constant DrawInfo& draw, float3 position,
                                   float3 normal, float3 direction, half roughness) {
    Reflection result = {0, 0};
    half remaining = 1;
    for (uint i = 0; i < kProbesPerDraw && draw.probes[i] != kProbeNone && remaining > 0.01h; ++i) {
        const uint index = draw.probes[i];
        constant Probe& probe = scene.probes[index];
        const half weight = probeWeight(probe, position) * remaining;
        if (weight <= 0) continue;
        // Rough reflections gather from all around the hit point, so they need less correction.
        const float3 corrected = parallaxDirection(probe, position, direction);
        result.radiance += weight * sampleProbeCube(scene, index, corrected, roughness);
        result.irradiance += weight * irradianceLuminance(probe, normal);
        remaining -= weight;
    }
    if (remaining > 0.01h) {
        result.radiance += remaining * sampleProbeCube(scene, 0, direction, roughness);
        result.irradiance += remaining * irradianceLuminance(scene.probes[0], normal);
    }
    return result;
}

inline half3 probeIrradiance(constant Scene& scene, constant DrawInfo& draw, float3 position, float3 normal) {
    half3 sum = 0;
    half remaining = 1;
    for (uint i = 0; i < kProbesPerDraw && draw.probes[i] != kProbeNone && remaining > 0.01h; ++i) {
        constant Probe& probe = scene.probes[draw.probes[i]];
        const half weight = probeWeight(probe, position) * remaining;
        if (weight <= 0) continue;
        sum += weight * evaluateIrradiance(probe, normal);
        remaining -= weight;
    }
    return sum + remaining * evaluateIrradiance(scene.probes[0], normal);
}

// ---- Fog ----

struct Fog {
    half3 inscatter;
    half transmittance;
};

inline float henyeyGreenstein(float cosine, float g) {
    const float d = 1 + g * g - 2 * g * cosine;
    return (1 - g * g) / (4 * M_PI_F * d * sqrt(d));
}

inline Fog fogForDepth(constant Scene& scene, float3 direction, float opticalDepth) {
    const float transmittance = exp(-opticalDepth);
    const float cosine = dot(direction, scene.sunDirection);
    const float phase = 0.75f * henyeyGreenstein(cosine, 0.6f) + 0.25f * henyeyGreenstein(cosine, 0.9f);
    const float3 scattered = scene.fogColor + scene.sunRadiance * phase;
    return {half3(scattered * (1 - transmittance)), half(transmittance)};
}

// Exponential height fog along a segment. `relative` runs from the eye to the shaded point.
inline Fog heightFog(constant Scene& scene, float3 eye, float3 relative) {
    const float distance = length(relative);
    const float density = scene.fogDensity * exp(min(-(eye.z - scene.fogHeight) * scene.fogFalloff, 20.0f));
    const float x = clamp(relative.z * scene.fogFalloff, -20.0f, 80.0f);
    const float average = abs(x) > 1e-3f ? (1 - exp(-x)) / x : 1 - 0.5f * x;
    return fogForDepth(scene, relative / max(distance, 1e-3f), density * distance * average);
}

// The same integral to infinity, for the sky.
inline Fog skyFog(constant Scene& scene, float3 eye, float3 direction) {
    const float density = scene.fogDensity * exp(min(-(eye.z - scene.fogHeight) * scene.fogFalloff, 20.0f));
    const float climb = max(direction.z * scene.fogFalloff, 1e-9f);
    return fogForDepth(scene, direction, min(density / climb, 80.0f));
}
