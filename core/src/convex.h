#pragma once
// Convex solids described by their face planes, prepared for exact box sweeps.
#include <optional>
#include <span>
#include <vector>

#include "bhop/math.h"

namespace bhop {

// Growing every plane of this shape by a box's extent gives exactly the Minkowski sum of the solid
// and the box. That needs the six axis planes, held as `bounds`, and one plane for each pair of
// solid edge and box edge that can touch first, held in `planes` after the solid's own faces.
struct ConvexShape {
    Aabb bounds;
    std::vector<Plane> planes;  // faces and edge bevels that are not axis-aligned
};

inline constexpr size_t kMaxFaces = 128;
inline constexpr double kWorldLimit = 131072;  // no solid may reach further from the origin

// nullopt if the half-spaces enclose nothing, are open, or leave the world.
std::optional<ConvexShape> convexShape(std::span<const Plane> faces);

// Face planes of the convex hull. Empty if the points are flat.
std::vector<Plane> hullPlanes(std::span<const Vec3> points);

}  // namespace bhop
