// Compute passes that run once while a map loads.
#include "brdf.h"
#include "environment.h"
#include "shadow.h"

// ---- Shadow pages ----

struct ShadowVarying {
    float4 clip [[position]];
    float3 normal;
    float bulge;
};
vertex ShadowVarying shadowVertex(uint vertexId [[vertex_id]], constant Scene& scene [[buffer(kSlotScene)]],
                                  constant ShadowRasterUniforms& raster [[buffer(kSlotPass)]]) {
    constant Vertex& v = scene.vertices[vertexId];
    return {raster.clipFromWorld * float4(float3(v.position), 1), decodeNormal(v.normal), v.bulge};
}

// The plane in which the pixels of this surface look for blockers, as world.metal chooses it.
//   rg: change of depth along the page's axes, in units per unit
//   b:  units the surface is lifted along the sun's rays
fragment half4 shadowPlaneFragment(ShadowVarying in [[stage_in]], constant Scene& scene [[buffer(kSlotScene)]],
                                   constant ShadowRasterUniforms& raster [[buffer(kSlotPass)]]) {
    float2 slope = float2(dfdx(in.clip.z), dfdy(in.clip.z)) * raster.slopeScale;
    float lift = 0;
    if (in.bulge > 0) {
        const float3 normal = normalize(in.normal);
        const float facing = dot(normal, scene.sunDirection);
        slope = shadowSlope(scene, normal, facing);
        lift = in.bulge / abs(facing);
    }
    return half4(half2(clamp(slope, -kSteepest, kSteepest)), half(lift), 0);
}

// Farthest and nearest depth in each block of kShadowBlockSize x kShadowBlockSize texels.
kernel void summarizeShadowBlocks(depth2d_array<float> depth [[texture(0)]],
                                  texture2d_array<float, access::write> blocks [[texture(5)]],
                                  constant ShadowClassifyUniforms& u [[buffer(kSlotPass)]],
                                  ushort2 id [[thread_position_in_grid]]) {
    float farthest = 0, nearest = 1;
    for (int y = 0; y < kShadowBlockSize; ++y) {
        for (int x = 0; x < kShadowBlockSize; ++x) {
            const float z = depth.read(uint2(id) * kShadowBlockSize + uint2(x, y), u.layer);
            farthest = max(farthest, z);
            nearest = min(nearest, z);
        }
    }
    blocks.write(float4(farthest, nearest, 0, 0), id, u.pageOfSubmission);
}

// What the kernels of all pixels in a cell can meet.
//   r: farthest depth inside the widest kernel
//   g: farthest depth inside a kernel of kShadowNarrow texels
//   b: nearest depth inside the widest kernel
//   a: farthest depth inside a kernel of kShadowMiddle texels
kernel void classifyShadowCells(texture2d_array<float> blocks [[texture(5)]],
                                texture2d_array<float, access::write> cells [[texture(7)]],
                                constant ShadowClassifyUniforms& u [[buffer(kSlotPass)]],
                                ushort2 id [[thread_position_in_grid]]) {
    constexpr float quantum = 1.0f / 65535;
    constexpr int perCell = kShadowCellSize / kShadowBlockSize, wide = kShadowPageBorder / kShadowBlockSize;
    const int2 first = int2(id) * perCell;
    float farthest = 0, farthestMiddle = 0, farthestNarrow = 0, nearest = 1;
    for (int y = -wide; y < perCell + wide; ++y) {
        for (int x = -wide; x < perCell + wide; ++x) {
            const int2 block = first + int2(x, y);
            if (any(block < 0) || any(block >= kShadowPageSize / kShadowBlockSize)) continue;
            const float2 depth = blocks.read(uint2(block), u.pageOfSubmission).rg;
            const int away = max(max(x - perCell, -1 - x), max(y - perCell, -1 - y)) * kShadowBlockSize;  // texels between it and the cell
            farthest = max(farthest, depth.r);
            nearest = min(nearest, depth.g);
            if (away < kShadowMiddle) farthestMiddle = max(farthestMiddle, depth.r);
            if (away < kShadowNarrow) farthestNarrow = max(farthestNarrow, depth.r);
        }
    }
    cells.write(float4(farthest + quantum, farthestNarrow + quantum, nearest, farthestMiddle + quantum), uint2(id), u.layer);
}

// How far around each texel a kernel can reach before it meets something that keeps sun from the surface
// there, as steps of kShadowGaps. Four texels at once, two bits for each. Far away, coarser mips stand for
// the finer ones.
kernel void measureShadowGaps(array<depth2d_array<float>, kShadowMipCount> depth [[texture(0)]],
                              texture2d_array<half> planes [[texture(4)]],
                              texture2d_array<uint, access::write> gaps [[texture(6)]],
                              constant ShadowClassifyUniforms& u [[buffer(kSlotPass)]],
                              ushort2 id [[thread_position_in_grid]]) {
    constexpr float kRings[kShadowMipCount + 1] = {0, 5, 9, 18, kShadowPageBorder - 2};  // texels of mip 0
    float2 slope[4];
    float4 height, gap;
    for (int i = 0; i < 4; ++i) {
        const uint2 texel = uint2(id) * 2 + uint2(i & 1, i >> 1);
        const float here = depth[0].read(texel, u.layer);
        const float3 plane = float3(planes.read(texel, u.pageOfSubmission).rgb);
        slope[i] = plane.xy * u.texel;
        height[i] = here * u.depthRange - shadowBias(u.texel, u.depthRange) - plane.z;
        gap[i] = here < 1 ? kShadowPageBorder : 0;
    }
    const float2 center = float2(id) * 2 + 1;
    for (int mip = 0; mip < kShadowMipCount && any(gap > kShadowGaps[1]); ++mip) {
        const float size = 1 << mip, inner = kRings[mip] - size, outer = kRings[mip + 1];
        // A pixel can lie anywhere on its texel. A blocker in a coarse one can be a fine one next to its centre.
        const float unsure = 0.71f * (mip == 0 ? 1 : 1 + size);
        const float2 first = round(center / size) - 5;
        for (int y = 0; y < 6; ++y) {
            for (int x = 0; x < 6; ++x) {
                const float2 corner = first + 2 * float2(x, y);
                const float4 stored = u.depthRange * depth[mip].gather(shadowSampler, corner * size / kShadowPageSize, u.layer);
                const float4 acrossX = (corner.x + kGatherX) * size - center.x, acrossY = (corner.y + kGatherY) * size - center.y;
                for (int i = 0; i < 4; ++i) {
                    const float4 dx = acrossX + (i & 1 ? -0.5f : 0.5f), dy = acrossY + (i >> 1 ? -0.5f : 0.5f);
                    const float4 distance = sqrt(dx * dx + dy * dy);
                    const float4 above = height[i] - stored + slope[i].x * dx + slope[i].y * dy;
                    const float4 nearest = max(distance - unsure, 0.0f);
                    const float4 free = select(nearest, 0, nearest * u.texel < above * u.sunTangent);
                    const float4 limit = select(float4(kShadowPageBorder), free, above > 0 && distance > inner && distance <= outer);
                    gap[i] = min(gap[i], min(min(limit.x, limit.y), min(limit.z, limit.w)));
                }
            }
        }
    }
    uint steps = 0;
    for (int i = 0; i < 4; ++i) {
        for (uint step = 1; step < 4 && gap[i] >= kShadowGaps[step]; ++step) steps += 1u << 2 * i;
    }
    gaps.write(uint4(steps), uint2(id), u.layer);
}

// ---- Reflections ----

kernel void skyToCube(texture2d<half> sky [[texture(0)]], texturecube<half, access::write> cube [[texture(1)]],
                      uint3 id [[thread_position_in_grid]]) {
    constexpr sampler wrap(filter::linear, mip_filter::linear, s_address::repeat, t_address::clamp_to_edge);
    // A quarter turn is a face of the cube and a quarter of the sky's width.
    const float lod = log2(sky.get_width() / 4.0f / (cube.get_width() * 4));
    half3 sum = 0;
    for (int i = 0; i < 16; ++i) {
        const float2 p = (float2(id.xy) + (float2(i & 3, i >> 2) + 0.5f) / 4) / cube.get_width() * 2 - 1;
        sum += sky.sample(wrap, skyUv(normalize(cubeDirection(id.z, p))), level(lod)).rgb;
    }
    cube.write(half4(sum / 16, 1), id.xy, id.z);
}

inline float2 hammersley(uint i, uint count) { return float2(float(i) / count, float(reverse_bits(i)) * 2.3283064365386963e-10f); }

inline float3x3 basisAround(float3 n) {
    const float s = n.z >= 0 ? 1 : -1;
    const float a = -1 / (s + n.z), b = n.x * n.y * a;
    return float3x3(float3(1 + s * n.x * n.x * a, s * b, -s * n.x), float3(b, s + n.y * n.y * a, -n.y), n);
}

inline float3 sampleGgx(float2 random, float alpha) {
    const float phi = 2 * M_PI_F * random.x;
    const float cosine = sqrt((1 - random.y) / (1 + (alpha * alpha - 1) * random.y));
    const float sine = sqrt(max(1 - cosine * cosine, 0.0f));
    return float3(sine * cos(phi), sine * sin(phi), cosine);
}

kernel void prefilterCube(texturecube<half> source [[texture(0)]],
                          texturecube_array<half, access::write> target [[texture(1)]],
                          constant CubeUniforms& u [[buffer(kSlotPass)]], uint3 id [[thread_position_in_grid]]) {
    const float2 p = (float2(id.xy) + 0.5f) / target.get_width() * 2 - 1;
    const float3 n = normalize(cubeDirection(id.z, p));
    if (u.sampleCount == 1) {
        target.write(source.sample(cubeSampler, n, level(log2(float(u.sourceSize) / target.get_width()))), id.xy, id.z, u.layer);
        return;
    }
    const float3x3 basis = basisAround(n);
    const float alpha = u.roughness * u.roughness;
    const float texelSolidAngle = 4 * M_PI_F / (6.0f * u.sourceSize * u.sourceSize);
    float3 sum = 0;
    float weightSum = 0;
    for (uint i = 0; i < u.sampleCount; ++i) {
        const float3 h = sampleGgx(hammersley(i, u.sampleCount), alpha);
        const float3 l = 2 * h.z * h - float3(0, 0, 1);
        if (l.z <= 0) continue;
        const float pdf = distributionGgx(h.z, alpha) * 0.25f;
        const float lod = 0.5f * log2(1 / (u.sampleCount * pdf * texelSolidAngle)) + 1;
        sum += float3(source.sample(cubeSampler, basis * l, level(max(lod, 0.0f))).rgb) * l.z;
        weightSum += l.z;
    }
    target.write(half4(half3(sum / weightSum), 1), id.xy, id.z, u.layer);
}

// Projects a cube onto spherical harmonics and convolves them to irradiance / pi. The constants of
// each basis function are folded in, so evaluateIrradiance only multiplies polynomials.
kernel void projectIrradiance(texturecube<half> source [[texture(0)]], device Probe* probes [[buffer(kSlotPass)]],
                              constant CubeUniforms& u [[buffer(kSlotExtra)]]) {
    const uint size = 16;
    const uint mip = uint(log2(float(source.get_width() / size)));
    float3 c[9] = {};
    float weightSum = 0;
    for (uint face = 0; face < 6; ++face) {
        for (uint y = 0; y < size; ++y) {
            for (uint x = 0; x < size; ++x) {
                const float2 p = (float2(x, y) + 0.5f) / size * 2 - 1;
                const float weight = pow(1 + dot(p, p), -1.5f);
                const float3 d = normalize(cubeDirection(face, p));
                const float3 radiance = float3(source.read(uint2(x, y), face, mip).rgb) * weight;
                weightSum += weight;
                c[0] += radiance;
                c[1] += radiance * d.y; c[2] += radiance * d.z; c[3] += radiance * d.x;
                c[4] += radiance * d.x * d.y; c[5] += radiance * d.y * d.z;
                c[6] += radiance * (3 * d.z * d.z - 1);
                c[7] += radiance * d.x * d.z; c[8] += radiance * (d.x * d.x - d.y * d.y);
            }
        }
    }
    // basis constant squared * cosine lobe / pi * sphere area
    const float band0 = 0.282095f * 0.282095f * 4 * M_PI_F;
    const float band1 = 0.488603f * 0.488603f * (2.0f / 3) * 4 * M_PI_F;
    const float band2a = 1.092548f * 1.092548f * 0.25f * 4 * M_PI_F;
    const float band2b = 0.315392f * 0.315392f * 0.25f * 4 * M_PI_F;
    const float band2c = 0.546274f * 0.546274f * 0.25f * 4 * M_PI_F;
    const float scale[9] = {band0, band1, band1, band1, band2a, band2a, band2b, band2a, band2c};
    for (int i = 0; i < 9; ++i) {
        const float3 value = c[i] * scale[i] / weightSum;
        probes[u.layer].irradiance[i] = float4(value, luminance(value));
    }
}

// Split-sum terms: reflectance = f0 * r + g.
kernel void integrateBrdf(texture2d<half, access::write> target [[texture(0)]], ushort2 id [[thread_position_in_grid]]) {
    const float nDotV = max((id.x + 0.5f) / target.get_width(), 1e-3f);
    const float roughness = (id.y + 0.5f) / target.get_height();
    const float alpha = max(roughness * roughness, 1e-3f);
    const float3 v = float3(sqrt(1 - nDotV * nDotV), 0, nDotV);
    float2 sum = 0;
    const uint count = 512;
    for (uint i = 0; i < count; ++i) {
        const float3 h = sampleGgx(hammersley(i, count), alpha);
        const float3 l = 2 * dot(v, h) * h - v;
        if (l.z <= 0) continue;
        const float vDotH = saturate(dot(v, h));
        const float visible = 4 * l.z * visibilitySmith(l.z, nDotV, alpha) * vDotH / h.z;
        const float fresnel = pow(1 - vDotH, 5.0f);
        sum += float2(1 - fresnel, fresnel) * visible;
    }
    target.write(half4(half2(sum / count), 0, 1), id);
}

// ---- Normal maps ----

// Lower levels average the normals and store how much they disagreed as slope deviation, which the
// shader turns into roughness. Level 0 does so for the texels around each one, because a pixel that
// is about as large as a texel still sees several of them.
inline float deviation(float3 mean) {
    const float r = clamp(length(mean), 1e-3f, 1.0f);
    const float variance = (1 - r * r) / max(3 * r - r * r * r, 1e-3f);  // 1 / kappa of a von Mises-Fisher lobe
    return sqrt(saturate(0.5f * variance));
}
kernel void importNormals(texture2d<float> source [[texture(0)]], texture2d<float, access::write> average [[texture(1)]],
                          texture2d<float, access::write> target [[texture(2)]], ushort2 id [[thread_position_in_grid]]) {
    const uint2 size = uint2(source.get_width(), source.get_height());
    const auto normal = [&](int x, int y) { return normalize(source.read((uint2(id) + size + uint2(int2(x, y))) % size).xyz * 2 - 1); };
    float3 around = 0;
    for (int y = -1; y <= 1; ++y)
        for (int x = -1; x <= 1; ++x) around += normal(x, y) * float((2 - abs(x)) * (2 - abs(y))) / 16;
    const float3 n = normal(0, 0);
    average.write(float4(n, 1), id);
    target.write(float4(n.xy * 0.5f + 0.5f, deviation(around), 1), id);
}
kernel void reduceNormals(texture2d<float> source [[texture(0)]], texture2d<float, access::write> average [[texture(1)]],
                          texture2d<float, access::write> target [[texture(2)]], ushort2 id [[thread_position_in_grid]]) {
    constexpr sampler repeat(filter::linear, address::repeat);
    const float2 uv = (float2(id) + 0.5f) / float2(target.get_width(), target.get_height());
    const float3 mean = source.sample(repeat, uv).xyz;
    average.write(float4(mean, 1), id);
    target.write(float4(normalize(mean).xy * 0.5f + 0.5f, deviation(mean), 1), id);
}
