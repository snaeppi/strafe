#pragma once
// Data layouts used by both C++ and Metal shaders.
#include <simd/simd.h>

#ifdef __METAL_VERSION__
#include <metal_stdlib>
#define GPU_POINTER(T) constant T*
#define GPU_TEXTURE(...) metal::__VA_ARGS__
#define SHARED_CONSTANT constant constexpr
#else
#import <Metal/Metal.h>
#define GPU_POINTER(T) MTLGPUAddress
#define GPU_TEXTURE(...) MTLResourceID
#define SHARED_CONSTANT inline constexpr
#endif

#ifndef __METAL_VERSION__
namespace bhop::gpu {
using packed_float3 = MTLPackedFloat3;
struct packed_float2 { float x, y; };
#endif

// Argument table slots, the same for every pipeline.
SHARED_CONSTANT int kSlotFrame = 0;
SHARED_CONSTANT int kSlotScene = 1;
SHARED_CONSTANT int kSlotPass = 2;
SHARED_CONSTANT int kSlotExtra = 3;

SHARED_CONSTANT uint32_t kProbeNone = 0xFF;
SHARED_CONSTANT uint32_t kProbesPerDraw = 8;
SHARED_CONSTANT int kProbeMipCount = 7;

// Shadow pages. A page is square, has a border so that filter kernels never leave it, and exists at
// kShadowMipCount resolutions, each rasterised on its own.
SHARED_CONSTANT int kShadowPageSize = 512;
SHARED_CONSTANT int kShadowPageBorder = 32;
SHARED_CONSTANT int kShadowPageInterior = kShadowPageSize - 2 * kShadowPageBorder;
SHARED_CONSTANT int kShadowMipCount = 4;
SHARED_CONSTANT int kShadowNarrow = 4;    // radius in texels of kernels that need no blocker search
SHARED_CONSTANT int kShadowMiddle = 12;   // radius in texels of the kernels at most shadow edges
SHARED_CONSTANT int kShadowBlockSize = 4;  // texels of mip 0, only while loading
SHARED_CONSTANT int kShadowCellSize = 8;  // texels of mip 0 per classification cell
SHARED_CONSTANT int kShadowCellsPerPage = kShadowPageSize / kShadowCellSize;
SHARED_CONSTANT uint32_t kShadowNoPage = 0xFFFF;

struct Vertex {
    packed_float3 position;
    uint32_t normal;   // octahedral, 2 x snorm16
    uint32_t tangent;  // octahedral, snorm16 and snorm15, top bit set when the bitangent flips. For
                       // kMaterialTwoLayers 12 and 11 bits, 8 bits with the share of the second, the top bit
    packed_float2 uv;
    packed_float2 lightmapUv;
    float bulge;  // height of the smooth surface over the flat triangles around here, 0 if flat
};

// Material::bits
SHARED_CONSTANT uint32_t kMaterialHasNormalMap = 1;
SHARED_CONSTANT uint32_t kMaterialHasEmissiveMap = 2;
SHARED_CONSTANT uint32_t kMaterialDeviationInOrm = 4;  // else it is the normal map's z
SHARED_CONSTANT uint32_t kMaterialPaint = 8;           // these three as in bmap.h
SHARED_CONSTANT uint32_t kMaterialVertexLight = 16;
SHARED_CONSTANT uint32_t kMaterialTwoLayers = 32;      // the second base colour is emissiveMap
SHARED_CONSTANT uint32_t kMaterialOnlyGlows = 64;      // black metal, on which light changes nothing
SHARED_CONSTANT uint32_t kWaterSea = 1, kWaterPool = 2;  // a pool ends with its surface

struct Material {
    simd_float4 baseColor;
    simd_float3 emissive;
    float roughness;
    float metallic;
    float normalScale;
    uint32_t bits;
    GPU_TEXTURE(texture2d<half>) baseColorMap;
    GPU_TEXTURE(texture2d<half>) normalMap;  // xy = normal.xy, z = slope deviation: sqrt(slope variance lost to filtering)
    GPU_TEXTURE(texture2d<half>) ormMap;
    GPU_TEXTURE(texture2d<half>) emissiveMap;
};

struct DrawInfo {
    uint32_t material;
    uint8_t probes[kProbesPerDraw];  // candidates, smallest box first, kProbeNone ends the list
};

// Entry 0 is the sky. Its box is unused.
struct Probe {
    simd_float3 position;
    simd_float3 boxMin, boxMax;
    float fade;            // units outside the box over which the probe fades out
    simd_float4 irradiance[9];  // spherical harmonics of irradiance / pi, rgb + luminance
};

struct ShadowPage {
    simd_float2 origin;  // light-space position of texel (0, 0) of mip 0, border included
    float texel;         // units per texel of mip 0
    float depthMin;      // light-space depth stored as 0
    float depthRange;    // light-space depth stored as 1, minus depthMin
};

struct Scene {
    GPU_POINTER(Vertex) vertices;
    GPU_POINTER(Material) materials;
    GPU_POINTER(DrawInfo) draws;
    GPU_POINTER(Probe) probes;
    GPU_POINTER(ShadowPage) shadowPages;
    GPU_TEXTURE(texture2d_array<half>) lightmap;
    GPU_TEXTURE(texture2d<half>) sky;
    GPU_TEXTURE(texturecube_array<half>) probeCubes;
    GPU_TEXTURE(texture2d<half>) environmentBrdf;
    GPU_TEXTURE(depth2d_array<float>) shadowDepth[kShadowMipCount];  // one view per mip, gather has no lod
    GPU_TEXTURE(texture2d_array<float>) shadowCells;
    GPU_TEXTURE(texture2d_array<uint>) shadowGaps;  // see kShadowGaps. One texel for 2 x 2 of shadowDepth
    GPU_TEXTURE(texture2d<ushort>) shadowTable;
    GPU_TEXTURE(texture2d<half>) waves;  // slope, slope squared, divergence of slope

    simd_float3 sunDirection;
    simd_float3 sunRadiance;  // irradiance / pi facing the sun
    float sunAngularRadius;
    simd_float3 fogColor;
    float fogDensity, fogHeight, fogFalloff;
    float waterHeight;
    uint32_t hasWater;  // 0, kWaterSea or kWaterPool
    uint32_t hasLightmap;
    simd_float3 waterColor;       // radiance scattered back per unit of incoming irradiance / pi
    simd_float3 waterExtinction;  // per unit
    float waveScale;

    simd_float3 lightRight, lightUp;  // light space is (dot(p, right), dot(p, up), -dot(p, sun))
    simd_float2 shadowTableOrigin;
    float shadowTableCell;
};

struct Frame {
    simd_float4x4 clipFromRelative;  // from position relative to the eye. Infinite far, reversed z
    simd_float3 eye;
    simd_float3 forward;
    simd_float3 right;  // scaled to the edge of the image at distance 1
    simd_float3 up;     // likewise
    simd_float2 targetSize;  // of the picture
    simd_float2 overlaySize;  // of what it is shown on
    float pixelAngle;  // radians per pixel at the image centre
    float time;
    float exposure;
    float headroom;
    float bloomStrength;
    uint32_t noise;  // changes every frame
    GPU_TEXTURE(texture2d<half>) mirror;  // the scene reflected in the water plane, with mips
    uint32_t hasMirror;
};

struct GhostUniforms {
    simd_float3 originFromEye;
    simd_float2 heading;  // cos, sin
    float height;
    float opacity;
};

// Load-time passes.
struct ShadowRasterUniforms {
    simd_float4x4 clipFromWorld;
    simd_float2 slopeScale;  // from stored depth per texel of mip 0 to units per unit
};
struct ShadowClassifyUniforms {
    float texel;
    float depthRange;
    float sunTangent;
    uint32_t layer;
    uint32_t pageOfSubmission;
};
struct CubeUniforms {
    float roughness;
    uint32_t sampleCount;
    uint32_t sourceSize;
    uint32_t layer;
};

#ifndef __METAL_VERSION__
}  // namespace bhop::gpu
#endif
