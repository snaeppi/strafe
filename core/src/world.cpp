#include "bhop/world.h"

#include <functional>
#include <limits>

#include "convex.h"

namespace bhop {
namespace {

constexpr float kMargin = 1.0f / 32;

bool boxesTouch(const Aabb& a, const Aabb& b) {
    return a.min.x <= b.max.x && a.min.y <= b.max.y && a.min.z <= b.max.z && a.max.x >= b.min.x &&
           a.max.y >= b.min.y && a.max.z >= b.min.z;
}
bool contains(const Aabb& outer, const Aabb& inner) {
    return outer.min.x <= inner.min.x && outer.min.y <= inner.min.y && outer.min.z <= inner.min.z &&
           outer.max.x >= inner.max.x && outer.max.y >= inner.max.y && outer.max.z >= inner.max.z;
}
Aabb merge(const Aabb& a, const Aabb& b) { return {min(a.min, b.min), max(a.max, b.max)}; }
float halfArea(const Aabb& b) {
    const Vec3 s = b.max - b.min;
    return s.x * s.y + s.y * s.z + s.z * s.x;
}
float component(Vec3 v, int axis) { return axis == 0 ? v.x : axis == 1 ? v.y : v.z; }

// Distances are in double so that rounding depends on the position alone, not on which brush of a
// flush surface is asked.
double boxDistance(const Plane& plane, const Aabb& hull, Vec3 origin) {
    const double x = double(origin.x) + double(plane.n.x > 0 ? hull.min.x : hull.max.x);
    const double y = double(origin.y) + double(plane.n.y > 0 ? hull.min.y : hull.max.y);
    const double z = double(origin.z) + double(plane.n.z > 0 ? hull.min.z : hull.max.z);
    return double(plane.n.x) * x + double(plane.n.y) * y + double(plane.n.z) * z - double(plane.d);
}

constexpr std::array<Vec3, 6> kAxisNormals = {
    Vec3{1, 0, 0}, {0, 1, 0}, {0, 0, 1}, {-1, 0, 0}, {0, -1, 0}, {0, 0, -1}};

// Clips the motion of a box against the planes of one solid, one plane at a time. Times are fractions
// of the motion.
class SolidClip {
public:
    // d0 and d1 are the distances from the box to the plane at the start and end of the motion.
    // Returns false once the box is known to miss the solid.
    bool add(double d0, double d1, Vec3 normal) {
        if (d0 >= 0) {
            startsOutside_ = true;
            if (d1 >= d0 || d1 > 0) return false;
            stop_ = std::max(stop_, (d0 - double(kMargin)) / (d0 - d1));
            // Near an edge the box is within the margin of several planes. The one it would reach
            // last is the one in its way, so the seam between two flush solids goes unnoticed.
            if (const double contact = d0 / (d0 - d1); contact > contact_) {
                contact_ = contact;
                normal_ = normal;
            }
        } else if (d1 > 0) {
            endsOutside_ = true;
            leave_ = std::min(leave_, d0 / (d0 - d1));
        }
        return true;
    }
    bool startsInside() const { return !startsOutside_; }
    bool staysInside() const { return !startsOutside_ && !endsOutside_; }
    bool hits() const { return startsOutside_ && stop_ < leave_; }
    float stop() const { return float(std::max(stop_, 0.0)); }
    Vec3 normal() const { return normal_; }

private:
    static constexpr double kNever = -std::numeric_limits<double>::infinity();
    double stop_ = kNever;     // when the box is within 1/32 of the solid
    double contact_ = kNever;  // when it would touch the solid
    double leave_ = 1;
    Vec3 normal_;
    bool startsOutside_ = false, endsOutside_ = false;
};

}  // namespace

World::World(MapData data) : data_(std::move(data)) {
    for (uint32_t i = 0; i < data_.brushes.size(); ++i)
        if (const auto solid = makeSolid(data_.brushes[i].firstPlane, data_.brushes[i].planeCount, i))
            solids_.push_back(*solid);
    for (const bmap::Volume& volume : data_.volumes)
        volumes_.push_back(makeSolid(volume.firstPlane, volume.planeCount, kNoBrush));
    if (solids_.empty()) return;
    nodes_.reserve(2 * solids_.size());
    nodes_.emplace_back();
    buildNode(0, 0, uint32_t(solids_.size()), 0);
}

std::optional<World::Solid> World::makeSolid(uint32_t firstPlane, uint32_t planeCount, uint32_t brush) {
    const auto shape = convexShape(std::span(data_.planes).subspan(firstPlane, planeCount));
    if (!shape) return std::nullopt;
    const Solid solid{shape->bounds, uint32_t(planes_.size()), uint32_t(shape->planes.size()), brush};
    planes_.insert(planes_.end(), shape->planes.begin(), shape->planes.end());
    return solid;
}

// Splits where the surface area heuristic is lowest. Past kBalancedDepth it halves instead, which
// bounds the depth and with it the stack in forEachSolid().
constexpr int kBalancedDepth = 32;
constexpr int kMaxDepth = 64;

void World::buildNode(uint32_t node, uint32_t first, uint32_t count, int depth) {
    constexpr uint32_t kLeafSize = 2;
    const auto begin = solids_.begin() + first;
    const auto end = begin + count;
    Aabb bounds = begin->bounds;
    for (auto s = begin; s != end; ++s) bounds = merge(bounds, s->bounds);
    nodes_[node] = {bounds, first, count};
    if (count <= kLeafSize) return;

    const auto sortAlong = [&](int axis) {
        std::sort(begin, end, [axis](const Solid& a, const Solid& b) {
            const float ca = component(a.bounds.min + a.bounds.max, axis);
            const float cb = component(b.bounds.min + b.bounds.max, axis);
            return ca != cb ? ca < cb : a.brush < b.brush;
        });
    };
    int bestAxis = 0;
    uint32_t bestSplit = count / 2;
    float bestCost = std::numeric_limits<float>::infinity();
    std::vector<float> rightArea(count);
    for (int axis = 0; axis < 3; ++axis) {
        sortAlong(axis);
        Aabb box = (end - 1)->bounds;
        for (uint32_t i = count - 1; i > 0; --i) {
            box = merge(box, begin[i].bounds);
            rightArea[i] = halfArea(box);
        }
        box = begin->bounds;
        for (uint32_t i = 1; i < count; ++i) {
            box = merge(box, begin[i - 1].bounds);
            const float cost = halfArea(box) * float(i) + rightArea[i] * float(count - i);
            if (depth < kBalancedDepth ? cost < bestCost : i == count / 2 && cost < bestCost) {
                bestCost = cost;
                bestAxis = axis;
                bestSplit = i;
            }
        }
    }
    sortAlong(bestAxis);
    const uint32_t children = uint32_t(nodes_.size());
    nodes_.resize(nodes_.size() + 2);
    nodes_[node].first = children;
    nodes_[node].count = 0;
    buildNode(children, first, bestSplit, depth + 1);
    buildNode(children + 1, first + bestSplit, count - bestSplit, depth + 1);
}

void World::forEachSolid(const Aabb& box, auto&& visit) const {
    if (nodes_.empty() || !boxesTouch(nodes_[0].bounds, box)) return;
    std::array<uint32_t, kMaxDepth> stack;
    size_t waiting = 0;
    uint32_t index = 0;
    while (true) {
        const Node& node = nodes_[index];
        if (node.count > 0) {
            for (uint32_t i = 0; i < node.count; ++i) {
                const Solid& solid = solids_[node.first + i];
                if (boxesTouch(solid.bounds, box) && !visit(solid)) return;
            }
        } else {
            const bool left = boxesTouch(nodes_[node.first].bounds, box);
            const bool right = boxesTouch(nodes_[node.first + 1].bounds, box);
            if (left || right) {
                if (left && right) stack[waiting++] = node.first + 1;
                index = left ? node.first : node.first + 1;
                continue;
            }
        }
        if (waiting == 0) return;
        index = stack[--waiting];
    }
}

// One sweep, built up solid by solid.
class World::SweepResult {
public:
    SweepResult(const World& world, const Aabb& hull, Vec3 a, Vec3 b)
        : world_(world), hull_(hull), a_(a), b_(b) {
        const Vec3 margin{kMargin, kMargin, kMargin};
        reach_ = {min(a, b) + hull.min - margin, max(a, b) + hull.max + margin};
    }
    const Aabb& reach() const { return reach_; }

    // Returns false once no other solid can change the result.
    bool add(const Solid& solid) {
        SolidClip clip;
        const auto addAxis = [&](double from, double to, double lo, double hi, double boxLo, double boxHi, size_t axis) {
            return clip.add(from + boxLo - hi, to + boxLo - hi, kAxisNormals[axis]) &&
                   clip.add(lo - boxHi - from, lo - boxHi - to, kAxisNormals[axis + 3]);
        };
        const Aabb& s = solid.bounds;
        if (!addAxis(a_.x, b_.x, s.min.x, s.max.x, hull_.min.x, hull_.max.x, 0) ||
            !addAxis(a_.y, b_.y, s.min.y, s.max.y, hull_.min.y, hull_.max.y, 1) ||
            !addAxis(a_.z, b_.z, s.min.z, s.max.z, hull_.min.z, hull_.max.z, 2))
            return true;
        for (uint32_t i = 0; i < solid.planeCount; ++i) {
            const Plane& plane = world_.planes_[solid.firstPlane + i];
            if (!clip.add(boxDistance(plane, hull_, a_), boxDistance(plane, hull_, b_), plane.n)) return true;
        }
        trace_.startSolid |= clip.startsInside();
        if (clip.staysInside()) {
            trace_ = {.fraction = 0, .brush = solid.brush, .startSolid = true, .allSolid = true};
            return false;
        }
        if (!clip.hits()) return true;
        // Ties go to the lower brush so that the result does not depend on the shape of the tree.
        const float stop = clip.stop();
        if (stop < trace_.fraction || (stop == trace_.fraction && solid.brush < trace_.brush)) {
            trace_.fraction = stop;
            trace_.normal = clip.normal();
            trace_.brush = solid.brush;
        }
        return true;
    }
    Trace trace() const {
        Trace trace = trace_;
        trace.end = trace.hit() ? a_ + (b_ - a_) * trace.fraction : b_;
        return trace;
    }

private:
    const World& world_;
    const Aabb& hull_;
    Vec3 a_, b_;
    Aabb reach_;
    Trace trace_;
};

Trace World::sweep(const Aabb& hull, Vec3 a, Vec3 b) const {
    SweepResult result(*this, hull, a, b);
    forEachSolid(result.reach(), [&](const Solid& solid) { return result.add(solid); });
    return result.trace();
}

Vicinity::Vicinity(const World& world, const Aabb& region) : world_(world), region_(region) {
    world.forEachSolid(region, [&](const World::Solid& solid) {
        complete_ = count_ < solids_.size();
        if (complete_) solids_[count_++] = &solid;
        return complete_;
    });
}

Trace Vicinity::sweep(const Aabb& hull, Vec3 a, Vec3 b) const {
    World::SweepResult result(world_, hull, a, b);
    if (!complete_ || !contains(region_, result.reach())) return world_.sweep(hull, a, b);
    for (size_t i = 0; i < count_; ++i)
        if (boxesTouch(solids_[i]->bounds, result.reach()) && !result.add(*solids_[i])) break;
    return result.trace();
}

const std::optional<World::Solid>& World::shapeOf(const bmap::Volume& volume) const {
    static const std::optional<Solid> kNone;
    const std::vector<bmap::Volume>& all = data_.volumes;
    const auto* const begin = all.data();
    if (std::less_equal<>{}(begin, &volume) && std::less<>{}(&volume, begin + all.size()))
        return volumes_[size_t(&volume - begin)];
    for (size_t i = 0; i < all.size(); ++i)
        if (all[i].firstPlane == volume.firstPlane && all[i].planeCount == volume.planeCount) return volumes_[i];
    return kNone;
}

bool World::overlaps(const bmap::Volume& volume, const Aabb& hull, Vec3 origin) const {
    const std::optional<Solid>& shape = shapeOf(volume);
    if (!shape) return false;
    const Solid& solid = *shape;
    const Aabb box{origin + hull.min, origin + hull.max};
    const Aabb& s = solid.bounds;
    if (box.min.x >= s.max.x || box.min.y >= s.max.y || box.min.z >= s.max.z || box.max.x <= s.min.x ||
        box.max.y <= s.min.y || box.max.z <= s.min.z)
        return false;
    for (uint32_t i = 0; i < solid.planeCount; ++i)
        if (boxDistance(planes_[solid.firstPlane + i], hull, origin) >= 0) return false;
    return true;
}

void addBox(MapData& map, Vec3 lo, Vec3 hi) {
    map.brushes.push_back({uint32_t(map.planes.size()), 6, 0, 0});
    for (const Vec3 n : kAxisNormals) map.planes.push_back({n, std::max(dot(n, lo), dot(n, hi))});
}

void addHull(MapData& map, std::span<const Vec3> points) {
    const std::vector<Plane> planes = hullPlanes(points);
    map.brushes.push_back({uint32_t(map.planes.size()), uint32_t(planes.size()), 0, 0});
    map.planes.insert(map.planes.end(), planes.begin(), planes.end());
}

}  // namespace bhop
