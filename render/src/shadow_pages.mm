#include "shadow_pages.h"

#include <array>
#include <cmath>

namespace bhop {
namespace {

using namespace gpu;

constexpr int kCoarsestLevel = 4;       // a page can cover 16 x 16 cells
constexpr float kFinestTexel = 0.25f;   // units
constexpr float kMostCells = 1024;      // along either side of the grid
constexpr float kPlayableReach = 192;   // units around brushes that count as close to the player
constexpr float kCoplanar = 0.05f;      // units
constexpr float kCasterReach = 6000;    // casters farther in front keep their shape but not their distance

struct Triangle {
    std::array<Vec3, 3> p;  // light space
    int level;
    bool casts, receives;
};

// Depth as a function of the position across the light.
struct DepthPlane {
    Vec3 point, normal;
    explicit DepthPlane(const Triangle& t = {}) : point(t.p[0]), normal(normalize(cross(t.p[1] - t.p[0], t.p[2] - t.p[0]))) {}
    bool steep() const { return std::abs(normal.z) < 1e-3f; }
    // How much deeper than the plane a point lies.
    float behind(Vec3 q) const { return dot(q - point, normal) / normal.z; }
};

struct Cell {
    float nearest = 1e30f, farthest = -1e30f;  // depth of the receivers inside
    int level = kCoarsestLevel;                // finest one asked for
    DepthPlane plane;                          // of the first receiver
    bool flat = true;                          // all receivers lie in that plane
    bool shadowed = false;                     // something may stand between a receiver and the sun
    bool hasReceiver() const { return farthest >= nearest; }
};

// A uniform grid over the playable solids' bounds, to ask how close a point is to one.
class PlayableRegion {
public:
    explicit PlayableRegion(const MapFile& map) {
        for (const bmap::Brush& brush : map.brushes) {
            const Aabb box = brushBounds(map.planes.subspan(brush.firstPlane, brush.planeCount));
            if (box.min.x <= box.max.x) boxes_.push_back({box.min - reach(), box.max + reach()});
        }
    }
    bool empty() const { return boxes_.empty(); }
    bool touches(const Aabb& box) const {
        return std::any_of(boxes_.begin(), boxes_.end(), [&](const Aabb& b) {
            return b.min.x <= box.max.x && b.max.x >= box.min.x && b.min.y <= box.max.y && b.max.y >= box.min.y &&
                   b.min.z <= box.max.z && b.max.z >= box.min.z;
        });
    }

private:
    static Vec3 reach() { return {kPlayableReach, kPlayableReach, kPlayableReach}; }

    static Aabb brushBounds(std::span<const Plane> planes) {
        Aabb box{{1e30f, 1e30f, 1e30f}, {-1e30f, -1e30f, -1e30f}};
        for (size_t i = 0; i < planes.size(); ++i) {
            for (size_t j = i + 1; j < planes.size(); ++j) {
                for (size_t k = j + 1; k < planes.size(); ++k) {
                    const Vec3 a = cross(planes[j].n, planes[k].n), b = cross(planes[k].n, planes[i].n), c = cross(planes[i].n, planes[j].n);
                    const float determinant = dot(planes[i].n, a);
                    if (std::abs(determinant) < 1e-5f) continue;
                    const Vec3 p = (a * planes[i].d + b * planes[j].d + c * planes[k].d) * (1 / determinant);
                    const bool corner = std::all_of(planes.begin(), planes.end(), [&](const Plane& plane) { return dot(plane.n, p) <= plane.d + 0.1f; });
                    if (corner) box = {min(box.min, p), max(box.max, p)};
                }
            }
        }
        return box;
    }

    std::vector<Aabb> boxes_;
};

std::vector<Triangle> collectTriangles(const MapFile& map, const LightSpace& light) {
    const PlayableRegion playable(map);
    std::vector<Triangle> triangles;
    triangles.reserve(map.indices.size() / 3);
    for (const bmap::Draw& draw : map.draws) {
        const uint32_t flags = map.materials[draw.material].flags;
        const bool casts = !(flags & (bmap::kMaterialWater | bmap::kMaterialGlass | bmap::kMaterialPaint | bmap::kMaterialCutout));
        const bool scenery = !playable.empty() && !playable.touches(draw.bounds);
        const int level = flags & bmap::kMaterialWater ? 3 : scenery ? 2 : 0;
        for (uint32_t i = draw.firstIndex; i < draw.firstIndex + draw.indexCount; i += 3) {
            const Vec3 a = map.vertices[map.indices[i]].position, b = map.vertices[map.indices[i + 1]].position,
                       c = map.vertices[map.indices[i + 2]].position;
            const bool receives = !(flags & bmap::kMaterialShadowOnly) && (dot(cross(b - a, c - a), light.sun) > 0 || (flags & bmap::kMaterialTwoSided));
            if (casts || receives) triangles.push_back({{light(a), light(b), light(c)}, level, casts, receives});
        }
    }
    return triangles;
}

struct Polygon {
    std::array<Vec3, 8> p;
    int count = 0;
};

// Keeps the part where sign * (component - limit) <= 0.
Polygon clip(const Polygon& in, float Vec3::*axis, float limit, float sign) {
    Polygon out;
    for (int i = 0; i < in.count; ++i) {
        const Vec3 a = in.p[size_t(i)], b = in.p[size_t((i + 1) % in.count)];
        const float da = sign * (a.*axis - limit), db = sign * (b.*axis - limit);
        if (da <= 0) out.p[size_t(out.count++)] = a;
        if ((da < 0 && db > 0) || (da > 0 && db < 0)) out.p[size_t(out.count++)] = lerp(a, b, da / (da - db));
    }
    return out;
}

struct Grid {
    float originX, originY, cell;
    int columns, rows;
    std::vector<Cell> cells;

    Grid(const Aabb& extent, float cellSize)
        : originX(extent.min.x), originY(extent.min.y), cell(cellSize),
          columns(int((extent.max.x - extent.min.x) / cellSize) + 1), rows(int((extent.max.y - extent.min.y) / cellSize) + 1),
          cells(size_t(columns) * size_t(rows)) {}

    int column(float x) const { return std::clamp(int((x - originX) / cell), 0, columns - 1); }
    int row(float y) const { return std::clamp(int((y - originY) / cell), 0, rows - 1); }

    // Call after adding all receivers. Cells reach a little into each other because filters do.
    void addCaster(const Triangle& source) {
        const float margin = cell * kShadowPageBorder / kShadowPageInterior;
        const Vec3 low = min(min(source.p[0], source.p[1]), source.p[2]), high = max(max(source.p[0], source.p[1]), source.p[2]);
        for (int r = row(low.y - margin); r <= row(high.y + margin); ++r) {
            for (int c = column(low.x - margin); c <= column(high.x + margin); ++c) {
                Cell& target = cells[size_t(r) * size_t(columns) + size_t(c)];
                if (target.shadowed || !target.hasReceiver() || low.z >= target.farthest) continue;
                if (!target.flat) {
                    target.shadowed = true;
                    continue;
                }
                const float x = originX + float(c) * cell - margin, y = originY + float(r) * cell - margin, size = cell + 2 * margin;
                const Polygon piece = clip(clip(clip(clip({{source.p[0], source.p[1], source.p[2]}, 3}, &Vec3::x, x, -1), &Vec3::x, x + size, 1),
                                                &Vec3::y, y, -1), &Vec3::y, y + size, 1);
                target.shadowed = std::any_of(piece.p.begin(), piece.p.begin() + piece.count,
                                              [&](Vec3 p) { return target.plane.behind(p) < -kCoplanar; });
            }
        }
    }

    void addReceiver(const Triangle& source) {
        Polygon triangle;
        std::copy(source.p.begin(), source.p.end(), triangle.p.begin());
        triangle.count = 3;
        const DepthPlane plane(source);
        const auto [lowY, highY] = std::minmax({source.p[0].y, source.p[1].y, source.p[2].y});
        for (int r = row(lowY); r <= row(highY); ++r) {
            const float y = originY + float(r) * cell;
            const Polygon strip = clip(clip(triangle, &Vec3::y, y, -1), &Vec3::y, y + cell, 1);
            if (strip.count == 0) continue;
            float lowX = 1e30f, highX = -1e30f;
            for (int i = 0; i < strip.count; ++i) {
                lowX = std::min(lowX, strip.p[size_t(i)].x);
                highX = std::max(highX, strip.p[size_t(i)].x);
            }
            for (int c = column(lowX); c <= column(highX); ++c) {
                const float x = originX + float(c) * cell;
                const Polygon piece = clip(clip(strip, &Vec3::x, x, -1), &Vec3::x, x + cell, 1);
                if (piece.count == 0) continue;
                Cell& target = cells[size_t(r) * size_t(columns) + size_t(c)];
                if (!target.hasReceiver()) target.plane = plane;
                target.flat = target.flat && !plane.steep() && std::all_of(piece.p.begin(), piece.p.begin() + piece.count, [&](Vec3 p) {
                    return std::abs(target.plane.behind(p)) < kCoplanar;
                });
                for (int i = 0; i < piece.count; ++i) {
                    target.nearest = std::min(target.nearest, piece.p[size_t(i)].z);
                    target.farthest = std::max(target.farthest, piece.p[size_t(i)].z);
                }
                target.level = std::min(target.level, source.level);
            }
        }
    }
};

// Covers the shadowed cells of a square block with one page, or splits it where finer pages are asked for.
void cover(const Grid& grid, int column, int row, int level, float texel, ShadowPlan& plan) {
    const int size = 1 << level;
    Cell merged;
    for (int r = row; r < std::min(row + size, grid.rows); ++r) {
        for (int c = column; c < std::min(column + size, grid.columns); ++c) {
            const Cell& cell = grid.cells[size_t(r) * size_t(grid.columns) + size_t(c)];
            if (!cell.shadowed) continue;
            merged.shadowed = true;
            merged.nearest = std::min(merged.nearest, cell.nearest);
            merged.farthest = std::max(merged.farthest, cell.farthest);
            merged.level = std::min(merged.level, cell.level);
        }
    }
    if (!merged.shadowed) return;
    if (merged.level < level) {
        const int step = size / 2;
        for (int i = 0; i < 4; ++i) cover(grid, column + (i & 1) * step, row + (i >> 1) * step, level - 1, texel, plan);
        return;
    }
    ShadowPage page{};
    page.texel = texel * float(size);
    page.origin = {grid.originX + float(column) * grid.cell - kShadowPageBorder * page.texel,
                   grid.originY + float(row) * grid.cell - kShadowPageBorder * page.texel};
    page.depthMin = merged.nearest - kCasterReach;
    page.depthRange = merged.farthest - page.depthMin + 4;
    for (int r = row; r < std::min(row + size, grid.rows); ++r) {
        for (int c = column; c < std::min(column + size, grid.columns); ++c) {
            // The others may lie outside the page's depth range, and need no page.
            const size_t index = size_t(r) * size_t(grid.columns) + size_t(c);
            if (grid.cells[index].shadowed) plan.table[index] = uint16_t(plan.pages.size());
        }
    }
    plan.pages.push_back(page);
}

ShadowPlan planWithTexel(const std::vector<Triangle>& triangles, const Aabb& extent, float texel) {
    Grid grid(extent, texel * kShadowPageInterior);
    for (const Triangle& triangle : triangles) {
        if (triangle.receives) grid.addReceiver(triangle);
    }
    for (const Triangle& triangle : triangles) {
        if (triangle.casts) grid.addCaster(triangle);
    }
    ShadowPlan plan;
    plan.columns = uint32_t(grid.columns);
    plan.rows = uint32_t(grid.rows);
    plan.origin = {grid.originX, grid.originY};
    plan.cell = grid.cell;
    plan.table.assign(grid.cells.size(), uint16_t(kShadowNoPage));
    const int step = 1 << kCoarsestLevel;
    for (int row = 0; row < grid.rows; row += step) {
        for (int column = 0; column < grid.columns; column += step) cover(grid, column, row, kCoarsestLevel, texel, plan);
    }
    return plan;
}

}  // namespace

LightSpace LightSpace::facing(Vec3 sun) {
    const Vec3 helper = std::abs(sun.z) < 0.99f ? Vec3{0, 0, 1} : Vec3{1, 0, 0};
    const Vec3 right = normalize(cross(helper, sun));
    return {right, cross(sun, right), sun};
}

Aabb LightSpace::bounds(const Aabb& box) const {
    Aabb result{{1e30f, 1e30f, 1e30f}, {-1e30f, -1e30f, -1e30f}};
    for (int i = 0; i < 8; ++i) {
        const Vec3 corner = (*this)({i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : box.min.z});
        result = {min(result.min, corner), max(result.max, corner)};
    }
    return result;
}

ShadowPlan planShadowPages(const MapFile& map, const LightSpace& light, uint32_t pageBudget) {
    const std::vector<Triangle> triangles = collectTriangles(map, light);
    Aabb extent{{1e30f, 1e30f, 1e30f}, {-1e30f, -1e30f, -1e30f}};  // nothing outside it is ever in shadow
    for (const Triangle& triangle : triangles) {
        if (!triangle.casts) continue;
        for (Vec3 p : triangle.p) extent = {min(extent.min, p), max(extent.max, p)};
    }
    if (extent.min.x > extent.max.x) return ShadowPlan{.table = {uint16_t(kShadowNoPage)}};
    // The page count falls with the square of the texel size, so a few corrections reach the budget.
    const float widest = std::max(extent.max.x - extent.min.x, extent.max.y - extent.min.y);
    float texel = std::max(kFinestTexel, widest / (kShadowPageInterior * kMostCells));
    ShadowPlan plan = planWithTexel(triangles, extent, texel);
    while (plan.pages.size() > pageBudget) {
        texel *= std::max(1.05f, std::sqrt(float(plan.pages.size()) / float(pageBudget)));
        plan = planWithTexel(triangles, extent, texel);
    }
    return plan;
}

}  // namespace bhop
