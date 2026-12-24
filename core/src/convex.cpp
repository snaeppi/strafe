#include "convex.h"

#include <array>
#include <cmath>

namespace bhop {
namespace {

struct Vec {
    double x = 0, y = 0, z = 0;
    Vec() = default;
    Vec(double x_, double y_, double z_) : x(x_), y(y_), z(z_) {}
    explicit Vec(Vec3 v) : x(v.x), y(v.y), z(v.z) {}
    Vec operator+(Vec b) const { return {x + b.x, y + b.y, z + b.z}; }
    Vec operator-(Vec b) const { return {x - b.x, y - b.y, z - b.z}; }
    Vec operator*(double s) const { return {x * s, y * s, z * s}; }
    Vec3 toFloat() const { return {float(x), float(y), float(z)}; }
};
double dot(Vec a, Vec b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
Vec cross(Vec a, Vec b) {
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
double length(Vec v) { return std::sqrt(dot(v, v)); }

struct HalfSpace {
    Vec n;
    double d;
    double distance(Vec p) const { return dot(n, p) - d; }
};
HalfSpace halfSpace(const Plane& plane) {
    const Vec n(plane.n);
    const double scale = 1 / length(n);
    return {n * scale, plane.d * scale};
}

constexpr double kOnPlane = 1e-6;
constexpr double kTouching = 1.0 / 128;  // planes that should share a corner miss it by about this
constexpr double kSameNormal = 1e-5;
constexpr double kMinEdge = 1.0 / 256;       // shorter edges come from rounding in the plane data
constexpr double kMinThickness = 1.0 / 256;
constexpr int kOpenEdge = -1;

bool sameNormal(Vec a, Vec b) { return length(a - b) < kSameNormal; }

struct Corner {
    Vec point;
    int neighbour;  // the plane across the edge from this corner to the next one
};
using Polygon = std::vector<Corner>;

Polygon hugeSquare(const HalfSpace& plane) {
    const Vec helper = std::abs(plane.n.z) < 0.9 ? Vec{0, 0, 1} : Vec{1, 0, 0};
    const Vec raw = cross(helper, plane.n);
    const Vec u = raw * (4 * kWorldLimit / length(raw));
    const Vec v = cross(plane.n, u);
    const Vec centre = plane.n * plane.d;
    return {{centre - u - v, kOpenEdge}, {centre + u - v, kOpenEdge},
            {centre + u + v, kOpenEdge}, {centre - u + v, kOpenEdge}};
}

Polygon clip(const Polygon& polygon, const HalfSpace& plane, int planeIndex) {
    Polygon kept;
    for (size_t i = 0; i < polygon.size(); ++i) {
        const Corner& from = polygon[i];
        const Vec to = polygon[(i + 1) % polygon.size()].point;
        const double d0 = plane.distance(from.point), d1 = plane.distance(to);
        const bool in0 = d0 <= kOnPlane, in1 = d1 <= kOnPlane;
        if (in0) kept.push_back(from);
        if (in0 != in1) {
            const Vec cut = from.point + (to - from.point) * (d0 / (d0 - d1));
            kept.push_back({cut, in0 ? planeIndex : from.neighbour});
        }
    }
    return kept;
}

struct Edge {
    Vec point, direction;
};

struct Skeleton {
    std::vector<int> faces;  // planes that bound the solid with a real face
    std::vector<Vec> vertices;
    std::vector<Edge> edges;
};

bool repeatsEarlierPlane(std::span<const HalfSpace> planes, size_t i) {
    for (size_t j = 0; j < i; ++j)
        if (sameNormal(planes[i].n, planes[j].n) && std::abs(planes[i].d - planes[j].d) < kMinEdge)
            return true;
    return false;
}

std::optional<Skeleton> skeleton(std::span<const HalfSpace> planes) {
    std::vector<bool> repeated(planes.size());
    for (size_t i = 0; i < planes.size(); ++i) repeated[i] = repeatsEarlierPlane(planes, i);

    Skeleton result;
    for (size_t i = 0; i < planes.size(); ++i) {
        if (repeated[i]) continue;
        Polygon polygon = hugeSquare(planes[i]);
        for (size_t j = 0; j < planes.size() && !polygon.empty(); ++j)
            if (j != i && !repeated[j]) polygon = clip(polygon, planes[j], int(j));
        if (polygon.size() < 3) continue;
        result.faces.push_back(int(i));
        for (size_t k = 0; k < polygon.size(); ++k) {
            const auto& [point, neighbour] = polygon[k];
            const Vec next = polygon[(k + 1) % polygon.size()].point;
            if (neighbour == kOpenEdge) return std::nullopt;
            if (std::max({std::abs(point.x), std::abs(point.y), std::abs(point.z)}) > kWorldLimit)
                return std::nullopt;
            result.vertices.push_back(point);
            if (int(i) < neighbour && length(next - point) > kMinEdge)
                result.edges.push_back({point, cross(planes[i].n, planes[size_t(neighbour)].n)});
        }
    }
    if (result.faces.size() < 4) return std::nullopt;
    return result;
}

double support(std::span<const Vec> vertices, Vec n) {
    double most = -INFINITY;
    for (const Vec v : vertices) most = std::max(most, dot(n, v));
    return most;
}

bool isAxis(Vec n) { return std::max({std::abs(n.x), std::abs(n.y), std::abs(n.z)}) > 1 - 1e-12; }

}  // namespace

std::optional<ConvexShape> convexShape(std::span<const Plane> faces) {
    if (faces.size() < 4 || faces.size() > kMaxFaces) return std::nullopt;
    std::vector<HalfSpace> planes;
    for (const Plane& face : faces) planes.push_back(halfSpace(face));
    const auto solid = skeleton(planes);
    if (!solid) return std::nullopt;

    ConvexShape shape;
    const auto& vertices = solid->vertices;
    shape.bounds.max = Vec{support(vertices, {1, 0, 0}), support(vertices, {0, 1, 0}),
                           support(vertices, {0, 0, 1})}.toFloat();
    shape.bounds.min = Vec{-support(vertices, {-1, 0, 0}), -support(vertices, {0, -1, 0}),
                           -support(vertices, {0, 0, -1})}.toFloat();

    std::vector<Vec> normals;
    for (const int face : solid->faces) {
        const HalfSpace& plane = planes[size_t(face)];
        if (-support(vertices, plane.n * -1) > plane.d - kMinThickness) return std::nullopt;
        if (isAxis(plane.n)) continue;
        normals.push_back(plane.n);
        shape.planes.push_back(faces[size_t(face)]);
    }
    for (const Edge& edge : solid->edges) {
        for (const Vec axis : {Vec{1, 0, 0}, Vec{0, 1, 0}, Vec{0, 0, 1}}) {
            const Vec raw = cross(edge.direction, axis);
            const double size = length(raw);
            if (size < 1e-5 * length(edge.direction)) continue;
            for (const double sign : {1.0, -1.0}) {
                const Vec n = raw * (sign / size);
                const bool touchesEdgeFirst = dot(n, edge.point) > support(vertices, n) - kTouching;
                if (!touchesEdgeFirst || isAxis(n)) continue;
                if (std::ranges::any_of(normals, [&](Vec m) { return sameNormal(m, n); })) continue;
                normals.push_back(n);
                const Vec3 rounded = n.toFloat();
                shape.planes.push_back({rounded, float(support(vertices, Vec(rounded)))});
            }
        }
    }
    return shape;
}

std::vector<Plane> hullPlanes(std::span<const Vec3> points) {
    constexpr double kFlat = 1e-3;
    struct Triangle {
        std::array<Vec, 3> corners;
        HalfSpace plane;
        double area;
    };
    std::vector<Triangle> triangles;
    const auto consider = [&](Vec a, Vec b, Vec c) {
        const Vec raw = cross(b - a, c - a);
        const double area = length(raw);
        const double longest = std::max({length(b - a), length(c - a), length(c - b)});
        if (area < 1e-6 * longest * longest) return;
        const Vec n = raw * (1 / area);
        const HalfSpace plane{n, dot(n, a)};
        if (std::ranges::all_of(points, [&](Vec3 p) { return plane.distance(Vec(p)) < kFlat; }))
            triangles.push_back({{a, b, c}, plane, area});
    };
    for (size_t i = 0; i < points.size(); ++i)
        for (size_t j = i + 1; j < points.size(); ++j)
            for (size_t k = j + 1; k < points.size(); ++k) {
                consider(Vec(points[i]), Vec(points[j]), Vec(points[k]));
                consider(Vec(points[i]), Vec(points[k]), Vec(points[j]));
            }
    // Large triangles have the most accurate normals, so they stand for the face they lie in.
    std::ranges::stable_sort(triangles, std::greater{}, &Triangle::area);
    std::vector<HalfSpace> faces;
    for (const Triangle& t : triangles) {
        const bool covered = std::ranges::any_of(faces, [&](const HalfSpace& face) {
            return dot(face.n, t.plane.n) > 0 && std::ranges::all_of(t.corners, [&](Vec corner) {
                       return std::abs(face.distance(corner)) < 2 * kFlat;
                   });
        });
        if (!covered) faces.push_back(t.plane);
    }
    if (faces.size() < 4) return {};
    std::vector<Plane> planes;
    for (const HalfSpace& f : faces) planes.push_back({f.n.toFloat(), float(f.d)});
    return planes;
}

}  // namespace bhop
