#pragma once
// Static collision world: convex brushes in a bounding volume hierarchy.
#include <array>
#include <cstdint>
#include <optional>
#include <span>
#include <string>
#include <vector>

#include "bhop/bmap.h"
#include "bhop/math.h"

namespace bhop {

inline constexpr uint32_t kNoBrush = 0xFFFFFFFF;

struct Trace {
    float fraction = 1;
    Vec3 end;
    Vec3 normal;                // of the plane that was hit, zero if none
    uint32_t brush = kNoBrush;  // the solid that was hit
    bool startSolid = false;
    bool allSolid = false;
    bool hit() const { return brush != kNoBrush; }
};

// Everything the simulation needs from a map. Rendering data stays in the file.
struct MapData {
    bmap::Meta meta{};
    std::vector<Plane> planes;
    std::vector<bmap::Brush> brushes;
    std::vector<bmap::Volume> volumes;
    std::vector<bmap::Spawn> spawns;
    std::vector<bmap::Teleport> teleports;
    std::optional<bmap::Rules> rules;
};

// Validates magic, version, chunk bounds and all indices. On failure returns nullopt and sets error.
std::optional<MapData> loadMap(const std::string& path, std::string& error);

class World {
public:
    explicit World(MapData data);

    // Sweeps the box `hull` (relative to the origin) from a to b. It stops 1/32 before the solid it
    // would run into.
    Trace sweep(const Aabb& hull, Vec3 a, Vec3 b) const;

    // `volume` is one of data().volumes, or a copy of one. Touching is not overlapping.
    bool overlaps(const bmap::Volume& volume, const Aabb& hull, Vec3 origin) const;

    const MapData& data() const { return data_; }

private:
    friend class Vicinity;
    class SweepResult;
    struct Solid {
        Aabb bounds;                      // also its six axis-aligned planes
        uint32_t firstPlane, planeCount;  // into planes_: the other faces and the edge bevels
        uint32_t brush;
    };
    struct Node {
        Aabb bounds;
        uint32_t first, count;  // count > 0: solids_[first, first + count), else children first, first + 1
    };
    const std::optional<Solid>& shapeOf(const bmap::Volume& volume) const;
    std::optional<Solid> makeSolid(uint32_t firstPlane, uint32_t planeCount, uint32_t brush);
    void buildNode(uint32_t node, uint32_t first, uint32_t count, int depth);
    // Calls visit(solid) for every solid whose bounds touch the box until it returns false.
    void forEachSolid(const Aabb& box, auto&& visit) const;

    MapData data_;
    std::vector<Plane> planes_;
    std::vector<Solid> solids_;
    std::vector<Node> nodes_;
    std::vector<std::optional<Solid>> volumes_;  // one per volume of data_
};

// The solids around one place, for many sweeps close together. Gives the same results as the world,
// also for sweeps that leave the region, which go to the world instead.
class Vicinity {
public:
    Vicinity(const World& world, const Aabb& region);
    Trace sweep(const Aabb& hull, Vec3 a, Vec3 b) const;

private:
    const World& world_;
    Aabb region_;
    std::array<const World::Solid*, 32> solids_;
    size_t count_ = 0;
    bool complete_ = true;  // false if there were more solids than fit
};

// Convenience for tests and tools: a brush from an axis-aligned box or a convex point set.
void addBox(MapData& map, Vec3 lo, Vec3 hi);
void addHull(MapData& map, std::span<const Vec3> points);

}  // namespace bhop
