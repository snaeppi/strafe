#pragma once
// Decides where the sun's shadow map needs texels. Light space is seen along the sun and cut into a
// grid of cells. Cells in which something can cast a shadow on a surface near playable geometry get a
// full-resolution page, distant scenery and water share coarser pages, and the rest gets none.
#include <vector>

#include "../shaders/shared.h"
#include "map_file.h"

namespace bhop {

struct LightSpace {
    Vec3 right, up, sun;  // orthonormal, `sun` points towards the sun
    static LightSpace facing(Vec3 sun);
    // x, y across the light, z away from the sun
    Vec3 operator()(Vec3 p) const { return {dot(p, right), dot(p, up), -dot(p, sun)}; }
    Aabb bounds(const Aabb& box) const;
};

struct ShadowPlan {
    std::vector<gpu::ShadowPage> pages;
    std::vector<uint16_t> table;  // page per cell, row by row, kShadowNoPage where empty
    uint32_t columns = 1, rows = 1;
    simd_float2 origin{};
    float cell = 1;  // units
};

ShadowPlan planShadowPages(const MapFile& map, const LightSpace& light, uint32_t pageBudget);

}  // namespace bhop
