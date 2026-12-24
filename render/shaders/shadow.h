#pragma once
// Sun visibility from the static shadow pages. Every comparison is made at a texel centre against
// the receiver's own plane, so large kernels need no slope bias. Depths are in units.
#include "common.h"

constexpr sampler shadowSampler(filter::nearest, address::clamp_to_edge);

constant float kMinPenumbraTexels = 3;
constant float kKernelRadius = 3.5f;  // texels, the most a block of 4 x 4 gathers holds
constant float kWidestKernel = kKernelRadius * (1 << (kShadowMipCount - 1));  // texels of mip 0
constant uint kBlockerMip = 2;
// What the two bits per texel in Scene::shadowGaps stand for: this many texels around it nothing is in the way.
constant float kShadowGaps[4] = {0, kMinPenumbraTexels + 0.01f, 8, 28};
constant float kSteepest = 16;  // units per unit
// Units per unit of texel size. Coarse texels reach over the folds between the flat triangles that stand
// for a curved surface, where the neighbour rises a little above the receiver's plane.
constant float kFoldBias = 0.25f;

// Units a surface is lifted towards the sun, against its own shadow.
inline float shadowBias(float texel, float depthRange) { return depthRange * (2.0f / 65535) + 0.03f + kFoldBias * texel; }

// Change of depth per unit along the light-space axes, on a plane with this normal. `facing` is its cosine to the sun.
inline float2 shadowSlope(constant Scene& scene, float3 normal, float facing) {
    return clamp(float2(dot(normal, scene.lightRight), dot(normal, scene.lightUp)) / facing, -kSteepest, kSteepest);
}

struct ShadowReceiver {
    uint layer;
    float2 texel;  // position in texels of mip 0
    float depth;   // units from the page's near plane, bias already applied
    float2 slope;  // see shadowSlope
    float texelSize;
    float depthRange;
};

// The gathers that hold every texel nearer than `radius` texels to the receiver.
struct TexelBlock {
    int width;      // gathers per axis
    float2 center;  // receiver in texels of the mip
    float2 first;   // corner of the first gather
    float texelSize;
    float mipSize;
};
inline TexelBlock texelBlock(thread const ShadowReceiver& receiver, uint mip, float radius) {
    const float scale = 1.0f / (1 << mip);
    const float2 center = receiver.texel * scale;
    const int width = clamp(int(ceil(radius)), 1, 4);
    return {width, center, round(center) - (width - 1), receiver.texelSize * (1 << mip), kShadowPageSize * scale};
}
constant float4 kGatherX = float4(-0.5f, 0.5f, 0.5f, -0.5f);
constant float4 kGatherY = float4(0.5f, 0.5f, -0.5f, -0.5f);

// Average distance from the receiver to whatever blocks the sun around it, 0 if nothing does. `widest`
// is the largest penumbra possible here, in units.
inline float blockerDistance(constant Scene& scene, thread const ShadowReceiver& receiver, float widest) {
    const TexelBlock block = texelBlock(receiver, kBlockerMip, widest / (receiver.texelSize * (1 << kBlockerMip)) + 2);
    const float window = 1 / square(kKernelRadius * block.texelSize);
    float distanceSum = 0, weightSum = 0;
    for (int y = 0; y < block.width; ++y) {
        for (int x = 0; x < block.width; ++x) {
            const float2 corner = block.first + 2 * float2(x, y);
            const float4 stored = receiver.depthRange * scene.shadowDepth[kBlockerMip].gather(shadowSampler, corner / block.mipSize, receiver.layer);
            const float4 dx = (corner.x - block.center.x + kGatherX) * block.texelSize;
            const float4 dy = (corner.y - block.center.y + kGatherY) * block.texelSize;
            const float4 blocked = receiver.depth + receiver.slope.x * dx + receiver.slope.y * dy - stored;
            const float4 offsetSquared = dx * dx + dy * dy;
            const float4 reach = blocked * scene.sunAngularRadius + 2 * block.texelSize;
            const float4 weight = select(float4(0), square(saturate(1 - offsetSquared * window)) * saturate(1 - sqrt(offsetSquared) / reach), blocked > 0);
            distanceSum += dot(weight, blocked);
            weightSum += dot(weight, 1);
        }
    }
    return weightSum > 1e-4f ? distanceSum / weightSum : 0;
}

// The width is known to the compiler, so that all gathers can be on their way at the same time.
template <int kWidth>
inline float kernelVisibility(depth2d_array<float> depth, thread const ShadowReceiver& receiver, thread const TexelBlock& block, half window) {
    float visible = 0, total = 0;
    for (int y = 0; y < kWidth; ++y) {
        for (int x = 0; x < kWidth; ++x) {
            const float2 corner = block.first + 2 * float2(x, y);
            const half4 dx = half4(corner.x - block.center.x + kGatherX), dy = half4(corner.y - block.center.y + kGatherY);
            const half4 weight = square(saturate(1 - (dx * dx + dy * dy) * window));
            const float4 stored = receiver.depthRange * depth.gather(shadowSampler, corner / block.mipSize, receiver.layer);
            const float4 plane = receiver.depth + block.texelSize * (receiver.slope.x * float4(dx) + receiver.slope.y * float4(dy));
            visible += dot(weight, select(half4(0), half4(1), plane <= stored));
            total += dot(weight, 1);
        }
    }
    return visible / total;
}

// Fraction of the kernel that sees the sun. `radius` in units.
inline float filteredVisibility(constant Scene& scene, thread const ShadowReceiver& receiver, float radius) {
    const uint mip = uint(clamp(ceil(log2(radius / (kKernelRadius * receiver.texelSize))), 0.0f, float(kShadowMipCount - 1)));
    const float texels = min(radius / (receiver.texelSize * (1 << mip)), kKernelRadius);
    const half window = half(1 / square(texels));
    return texels <= 3 ? kernelVisibility<3>(scene.shadowDepth[mip], receiver, texelBlock(receiver, mip, 3), window)
                       : kernelVisibility<4>(scene.shadowDepth[mip], receiver, texelBlock(receiver, mip, 4), window);
}

// Finds the page a point falls on. False where nothing can block the sun.
inline bool findReceiver(constant Scene& scene, float3 position, float3 surfaceNormal, float facing, thread ShadowReceiver& receiver) {
    const float2 light = float2(dot(position, scene.lightRight), dot(position, scene.lightUp));
    const float2 cell = (light - scene.shadowTableOrigin) / scene.shadowTableCell;
    const float2 tableSize = float2(scene.shadowTable.get_width(), scene.shadowTable.get_height());
    if (any(cell < 0) || any(cell >= tableSize)) return false;
    receiver.layer = scene.shadowTable.read(ushort2(cell)).r;
    if (receiver.layer == kShadowNoPage) return false;

    constant ShadowPage& page = scene.shadowPages[receiver.layer];
    receiver.texel = (light - page.origin) / page.texel;
    receiver.slope = shadowSlope(scene, surfaceNormal, facing);
    receiver.depth = -dot(position, scene.sunDirection) - page.depthMin - shadowBias(page.texel, page.depthRange);
    receiver.texelSize = page.texel;
    receiver.depthRange = page.depthRange;
    return true;
}

// True if all of a kernel of `radius` units is sure to lie in shadow.
inline bool deepInShadow(thread const ShadowReceiver& receiver, float4 around, float radius) {
    const float texels = radius / receiver.texelSize;
    const float2 farthest = texels <= kKernelRadius ? float2(kShadowNarrow, around.g) : texels <= kShadowMiddle ? float2(kShadowMiddle, around.a)
                                                                                      : float2(kWidestKernel, around.r);
    const float steepness = abs(receiver.slope.x) + abs(receiver.slope.y);
    return receiver.depth - steepness * farthest.x * receiver.texelSize > farthest.y * receiver.depthRange;
}

// True if the page shows the receiver's own surface around it, and not a neighbour that hides a narrow face.
// `lift` is how far the receiver was moved towards the sun, without the bias.
inline bool seesOwnSurface(constant Scene& scene, thread const ShadowReceiver& receiver, float lift) {
    const float2 corner = round(receiver.texel);
    const float4 stored = receiver.depthRange * scene.shadowDepth[0].gather(shadowSampler, corner / kShadowPageSize, receiver.layer);
    const float4 dx = (corner.x - receiver.texel.x + kGatherX) * receiver.texelSize;
    const float4 dy = (corner.y - receiver.texel.y + kGatherY) * receiver.texelSize;
    const float4 raised = stored - receiver.depth - receiver.slope.x * dx - receiver.slope.y * dy;
    const float imprecision = receiver.depthRange * (2.0f / 65535) + 0.02f + lift;
    return all(abs(raised - lift - shadowBias(receiver.texelSize, receiver.depthRange)) < imprecision);
}

// `bulge` is how far the smooth surface rises above this point of the flat triangle that stands for it, and
// `footprint` the size of the pixel on the surface, both in units.
inline float sunVisibility(constant Scene& scene, float3 position, float3 surfaceNormal, float bulge, float footprint) {
    const float facing = dot(surfaceNormal, scene.sunDirection);
    if (facing <= 1e-3f) return 0;
    ShadowReceiver receiver;
    // From the smooth surface a curved shape does not shadow itself with its own triangles.
    if (!findReceiver(scene, position + surfaceNormal * bulge, surfaceNormal, facing, receiver)) return 1;

    // Most pixels are far from any shadow edge, and the summary of their surroundings settles them.
    const float4 around = scene.shadowCells.read(ushort2(receiver.texel / float(kShadowCellSize)), receiver.layer);
    const float nearest = around.b * receiver.depthRange;
    const float smallest = max(footprint, kMinPenumbraTexels * receiver.texelSize);
    const float widest = (receiver.depth - nearest) * scene.sunAngularRadius;
    if (deepInShadow(receiver, around, max(smallest, widest))) return 0;
    const ushort2 texel = ushort2(receiver.texel);
    const uint steps = scene.shadowGaps.read(texel / 2, receiver.layer).r >> 2 * (texel.x % 2 + texel.y % 2 * 2);
    if (kShadowGaps[steps & 3] * receiver.texelSize > smallest && seesOwnSurface(scene, receiver, bulge / facing)) return 1;

    float radius = smallest;
    if (widest > smallest) {
        radius = max(blockerDistance(scene, receiver, widest) * scene.sunAngularRadius, smallest);
        if (deepInShadow(receiver, around, radius)) return 0;
    }
    return filteredVisibility(scene, receiver, min(radius, kWidestKernel * receiver.texelSize));
}

// The same for light that comes from a volume rather than a surface, with an edge some units wide.
inline float blurredSunVisibility(constant Scene& scene, float3 position) {
    ShadowReceiver receiver;
    if (!findReceiver(scene, position, scene.sunDirection, 1, receiver)) return 1;
    return filteredVisibility(scene, receiver, 2 * (1 << (kShadowMipCount - 1)) * receiver.texelSize);
}
