#pragma once
// Everything the GPU needs to draw one map.
#include <cmath>
#include <vector>

#include "gpu.h"
#include "map_file.h"
#include "textures.h"

namespace bhop {

constexpr MTLPixelFormat kShadowPlaneFormat = MTLPixelFormatRGBA16Float;

// Resolution-independent pipelines and textures shared by all maps.
struct SharedAssets {
    TexturePipelines textures;
    id<MTLRenderPipelineState> captureOpaque, captureCutout, captureSky, shadowRaster, shadowPlanes;
    id<MTLComputePipelineState> summarizeShadowBlocks, classifyShadowCells, measureShadowGaps, skyToCube, prefilterCube, projectIrradiance;
    id<MTLDepthStencilState> depthWrite, depthTest, shadowDepth;
    id<MTLTexture> environmentBrdf, waves, white;
};

struct DrawItem {
    Aabb bounds;
    MTLGPUAddress indices;
    uint32_t indexCount;
    uint32_t id;  // into Scene::draws
};

struct Frustum {
    Plane sides[4];  // relative to the eye, normals point out
    float floor = -INFINITY;  // height below which nothing counts as visible
    static Frustum of(const gpu::Frame& frame);
    bool sees(const Aabb& box, simd_float3 eye) const;
};

struct DrawCounts {
    uint32_t draws = 0, triangles = 0;
    void operator+=(DrawCounts other) { draws += other.draws, triangles += other.triangles; }
};

class MapScene {
public:
    static std::unique_ptr<MapScene> load(Gpu& gpu, const SharedAssets& assets, const std::string& path, std::string& error);

    // Draws what the frustum sees with whatever pipeline is set. `seen` is from seenFrom().
    DrawCounts drawVisible(id<MTL4RenderCommandEncoder> encoder, std::span<const DrawItem> items, const Frustum& frustum, simd_float3 eye,
                           const uint32_t* seen) const;

    bool seesWater(const Frustum& frustum, simd_float3 eye) const;

    // Which draws may be visible from a point, one bit for each, or null if all of them.
    const uint32_t* seenFrom(simd_float3 eye) const;

    std::vector<DrawItem> opaque, twoSided, cutout, water, glass, shadowOnly;
    id<MTLBuffer> scene;  // gpu::Scene
    id<MTLResidencySet> residency;
    float exposure = 1;
    float steadiness = 0;
    float waterHeight = 0;

private:
    struct Loader;
    std::vector<bmap::Node> nodes_;
    std::vector<uint32_t> seen_;
    size_t seenWords_ = 0;  // per cluster
    NSMutableArray* views = [NSMutableArray array];  // texture views the shaders use, kept alive here
};

}  // namespace bhop
