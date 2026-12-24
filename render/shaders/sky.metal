#include "water.h"

constant bool kCapture [[function_constant(0)]];
constant bool kMirror [[function_constant(1)]];

struct SkyVarying {
    float4 clip [[position]];
    float3 direction;
};

// Drawn at the far plane after opaque geometry.
vertex SkyVarying skyVertex(uint vertexId [[vertex_id]], constant Frame& frame [[buffer(kSlotFrame)]]) {
    const float4 clip = fullscreenPosition(vertexId, 0);
    return {clip, frame.forward + frame.right * clip.x + frame.up * clip.y};
}

constexpr sampler skySampler(filter::linear, mip_filter::nearest, s_address::repeat, t_address::clamp_to_edge);

inline float3 sunDisc(constant Scene& scene, constant Frame& frame, float3 direction) {
    const float angle = 2 * asin(min(0.5f * length(direction - scene.sunDirection), 1.0f));
    const float edge = frame.pixelAngle;
    const float coverage = saturate((scene.sunAngularRadius - angle) / edge + 0.5f);
    if (coverage <= 0) return 0;
    const float rim = saturate(angle / scene.sunAngularRadius);
    const float3 limb = pow(max(1 - rim * rim, 1e-3f), 0.5f * float3(0.4f, 0.5f, 0.65f));
    return coverage * limb * min(scene.sunRadiance / square(scene.sunAngularRadius), 20000.0f);
}

inline half3 sampleSky(constant Scene& scene, constant Frame& frame, float3 direction) {
    // The kernel is wide enough for pixels of up to 1.4 texels. Small pictures need the lower mips.
    const float texels = frame.pixelAngle * scene.sky.get_width() * (0.5f * M_1_PI_F);
    const uint mip = min(uint(max(log2(texels) + 0.5f, 0.0f)), scene.sky.get_num_mip_levels() - 1);
    const FilterTaps taps = bicubicTaps(skyUv(direction), float2(scene.sky.get_width(mip), scene.sky.get_height(mip)));
    half3 color = 0;
    for (uint i = 0; i < 4; ++i) color += taps.weight[i] * scene.sky.sample(skySampler, taps.uv[i], level(mip)).rgb;
    return color;
}

fragment half4 skyFragment(SkyVarying in [[stage_in]], constant Frame& frame [[buffer(kSlotFrame)]],
                           constant Scene& scene [[buffer(kSlotScene)]]) {
    const float3 direction = normalize(in.direction);
    if (kMirror) {
        const float3 surface = float3(frame.eye.xy, scene.waterHeight);
        const Fog fog = skyFog(scene, surface, direction);
        return half4(sampleSky(scene, frame, direction) * fog.transmittance + fog.inscatter, 1);
    }
    const bool underwater = scene.hasWater && frame.eye.z <= scene.waterHeight;
    if (underwater && direction.z < 0.05f) return half4(deepWater(scene, frame.eye.xy, openSkyIrradiance(scene)), 1);
    if (scene.hasWater == kWaterSea && !underwater && direction.z < 0) {
        // Open water without a bottom, for where the map's floor or its water surface ends.
        const float3 toSurface = direction * (scene.waterHeight - frame.eye.z) / direction.z;
        const half3 deep = deepWater(scene, frame.eye.xy + toSurface.xy, openSkyIrradiance(scene));
        const half3 mirrored = sampleProbeCube(scene, 0, float3(direction.xy, -direction.z), 0.3h);
        const half3 color = mix(deep, mirrored, waterFresnel(-half(direction.z), kTypicalSlope));
        if (kCapture) return half4(color, 1);
        const Fog fog = heightFog(scene, frame.eye, toSurface);
        return half4(color * fog.transmittance + fog.inscatter, 1);
    }
    half3 color = sampleSky(scene, frame, direction);
    if (kCapture) return half4(color, 1);
    color += half3(sunDisc(scene, frame, direction));
    const Fog fog = skyFog(scene, frame.eye, direction);
    return half4(color * fog.transmittance + fog.inscatter, 1);
}
