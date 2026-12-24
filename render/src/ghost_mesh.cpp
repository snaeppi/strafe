#include "ghost_mesh.h"

#include <array>

namespace bhop {
namespace {

// The figure is a set of tapered capsules melted together, given as joints with a radius.
struct Bone {
    Vec3 a, b;
    float ra, rb;
};
constexpr Bone kBones[] = {
    // head and neck
    {{0.092f, 0, 0.905f}, {0.080f, 0, 0.935f}, 0.050f, 0.058f},
    {{0.045f, 0, 0.800f}, {0.075f, 0, 0.880f}, 0.034f, 0.030f},
    // chest, waist, hips
    {{0.035f, -0.050f, 0.755f}, {0.035f, 0.050f, 0.755f}, 0.066f, 0.066f},
    {{0.022f, -0.032f, 0.680f}, {0.022f, 0.032f, 0.680f}, 0.062f, 0.062f},
    {{0.008f, -0.022f, 0.600f}, {0.008f, 0.022f, 0.600f}, 0.054f, 0.054f},
    {{-0.004f, -0.036f, 0.530f}, {-0.004f, 0.036f, 0.530f}, 0.060f, 0.060f},
    // trailing leg
    {{0.000f, -0.050f, 0.505f}, {-0.030f, -0.062f, 0.290f}, 0.058f, 0.038f},
    {{-0.030f, -0.062f, 0.290f}, {-0.150f, -0.064f, 0.110f}, 0.038f, 0.021f},
    {{-0.150f, -0.064f, 0.100f}, {-0.105f, -0.066f, 0.030f}, 0.022f, 0.016f},
    // leading leg
    {{0.000f, 0.050f, 0.505f}, {0.115f, 0.062f, 0.325f}, 0.058f, 0.038f},
    {{0.115f, 0.062f, 0.325f}, {0.065f, 0.064f, 0.110f}, 0.038f, 0.021f},
    {{0.060f, 0.064f, 0.096f}, {0.138f, 0.068f, 0.062f}, 0.022f, 0.016f},
    // right arm
    {{0.036f, -0.118f, 0.778f}, {0.012f, -0.190f, 0.655f}, 0.035f, 0.024f},
    {{0.012f, -0.190f, 0.655f}, {0.110f, -0.212f, 0.580f}, 0.024f, 0.016f},
    {{0.110f, -0.212f, 0.580f}, {0.150f, -0.208f, 0.566f}, 0.017f, 0.013f},
    // left arm
    {{0.036f, 0.118f, 0.778f}, {-0.055f, 0.185f, 0.672f}, 0.035f, 0.024f},
    {{-0.055f, 0.185f, 0.672f}, {-0.030f, 0.250f, 0.560f}, 0.024f, 0.016f},
    {{-0.030f, 0.250f, 0.560f}, {-0.008f, 0.265f, 0.528f}, 0.017f, 0.013f},
};
constexpr float kMelt = 0.020f;

float distanceToFigure(Vec3 p) {
    float result = 1;
    for (const Bone& bone : kBones) {
        const Vec3 along = bone.b - bone.a;
        const float t = std::clamp(dot(p - bone.a, along) / dot(along, along), 0.0f, 1.0f);
        const float d = length(p - (bone.a + along * t)) - (bone.ra + (bone.rb - bone.ra) * t);
        const float h = std::max(kMelt - std::abs(result - d), 0.0f) / kMelt;
        result = std::min(result, d) - h * h * h * kMelt * (1.0f / 6);
    }
    return result;
}

Vec3 outward(Vec3 p) {
    constexpr float e = 0.004f;
    return normalize({distanceToFigure({p.x + e, p.y, p.z}) - distanceToFigure({p.x - e, p.y, p.z}),
                      distanceToFigure({p.x, p.y + e, p.z}) - distanceToFigure({p.x, p.y - e, p.z}),
                      distanceToFigure({p.x, p.y, p.z + e}) - distanceToFigure({p.x, p.y, p.z - e})});
}

}  // namespace

// Naive surface nets: one vertex per grid cell the surface passes, one quad per crossed grid edge.
GhostMesh buildGhostMesh() {
    constexpr float cell = 0.0095f;
    constexpr Vec3 low{-0.20f, -0.26f, -0.01f}, high{0.20f, 0.31f, 1.02f};
    constexpr int nx = int((high.x - low.x) / cell), ny = int((high.y - low.y) / cell), nz = int((high.z - low.z) / cell);
    const auto index = [](int x, int y, int z) { return size_t(z) * (nx + 1) * (ny + 1) + size_t(y) * (nx + 1) + size_t(x); };
    const auto corner = [&](int x, int y, int z) { return low + Vec3{float(x), float(y), float(z)} * cell; };

    std::vector<float> field(size_t(nx + 1) * (ny + 1) * (nz + 1));
    for (int z = 0; z <= nz; ++z)
        for (int y = 0; y <= ny; ++y)
            for (int x = 0; x <= nx; ++x) field[index(x, y, z)] = distanceToFigure(corner(x, y, z));

    GhostMesh mesh;
    std::vector<uint32_t> vertexOfCell(field.size());
    for (int z = 0; z < nz; ++z) {
        for (int y = 0; y < ny; ++y) {
            for (int x = 0; x < nx; ++x) {
                Vec3 sum;
                int crossings = 0;
                for (int edge = 0; edge < 12; ++edge) {
                    const int axis = edge / 4, u = edge & 1, v = edge >> 1 & 1;
                    const std::array<int, 3> from = axis == 0 ? std::array{0, u, v} : axis == 1 ? std::array{u, 0, v} : std::array{u, v, 0};
                    std::array<int, 3> to = from;
                    to[size_t(axis)] = 1;
                    const float a = field[index(x + from[0], y + from[1], z + from[2])], b = field[index(x + to[0], y + to[1], z + to[2])];
                    if ((a < 0) == (b < 0)) continue;
                    sum += lerp(corner(x + from[0], y + from[1], z + from[2]), corner(x + to[0], y + to[1], z + to[2]), a / (a - b));
                    ++crossings;
                }
                if (crossings == 0) continue;
                const Vec3 p = sum * (1 / float(crossings));
                vertexOfCell[index(x, y, z)] = uint32_t(mesh.vertices.size());
                mesh.vertices.push_back({p, outward(p)});
            }
        }
    }
    const auto quad = [&](size_t a, size_t b, size_t c, size_t d, bool flip) {
        const uint32_t v[4] = {vertexOfCell[a], vertexOfCell[b], vertexOfCell[c], vertexOfCell[d]};
        const int order[2][6] = {{0, 1, 2, 0, 2, 3}, {0, 2, 1, 0, 3, 2}};
        for (int i : order[flip]) mesh.indices.push_back(v[i]);
    };
    for (int z = 1; z < nz; ++z) {
        for (int y = 1; y < ny; ++y) {
            for (int x = 1; x < nx; ++x) {
                const bool inside = field[index(x, y, z)] < 0;
                if (inside != (field[index(x + 1, y, z)] < 0))
                    quad(index(x, y - 1, z - 1), index(x, y, z - 1), index(x, y, z), index(x, y - 1, z), !inside);
                if (inside != (field[index(x, y + 1, z)] < 0))
                    quad(index(x - 1, y, z - 1), index(x - 1, y, z), index(x, y, z), index(x, y, z - 1), !inside);
                if (inside != (field[index(x, y, z + 1)] < 0))
                    quad(index(x - 1, y - 1, z), index(x, y - 1, z), index(x, y, z), index(x - 1, y, z), !inside);
            }
        }
    }
    return mesh;
}

}  // namespace bhop
