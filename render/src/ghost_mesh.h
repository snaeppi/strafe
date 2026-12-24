#pragma once
#include <cstdint>
#include <vector>

#include "bhop/math.h"

namespace bhop {

struct GhostMesh {
    struct Vertex {
        Vec3 position, normal;
    };
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;  // counter-clockwise seen from outside
};

// A smooth figure in mid-hop, one unit tall, feet at the origin, facing +x.
GhostMesh buildGhostMesh();

}  // namespace bhop
