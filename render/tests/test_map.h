#pragma once
// Builds small maps for the tests and writes them to a folder that disappears with the object.
#include <array>
#include <filesystem>
#include <functional>
#include <span>
#include <string>
#include <vector>

#include "bhop/bmap.h"

namespace test {

using bhop::Vec3;

class TestMap {
public:
    TestMap();
    TestMap(const TestMap&) = delete;
    ~TestMap();

    bhop::bmap::Environment environment{};
    std::vector<bhop::bmap::Material> materials;
    std::vector<bhop::bmap::Node> nodes;
    std::vector<uint32_t> seen;

    // Rough and black, with no light of its own. Returns its index.
    uint32_t material(Vec3 color, Vec3 emissive = {});
    // Corners origin, origin + u, origin + u + v, origin + v. Faces cross(u, v).
    // Returns its four vertices, which stay where they are until the next one.
    std::span<bhop::bmap::Vertex> quad(uint32_t material, Vec3 origin, Vec3 u, Vec3 v);
    // Flat strips along y that stand for a smooth surface over x from -reach to reach.
    void curvedFloor(uint32_t material, float reach, float stripWidth, const std::function<float(float x)>& height);
    // All six sides, facing outwards, or inwards for a room.
    void box(const std::array<uint32_t, 6>& materials, Vec3 low, Vec3 high, bool inwards = false);
    void box(uint32_t material, Vec3 low, Vec3 high) { box({material, material, material, material, material, material}, low, high); }
    void probe(Vec3 position, Vec3 low, Vec3 high) { probes_.push_back({position, 0, {low, high}}); }

    void sky(const std::function<Vec3(Vec3 direction)>& color);
    // The same light everywhere, one value per layer.
    void lightmap(const std::array<Vec3, 3>& layers);
    // One flat colour in a PNG, `linear` for normal maps and the like.
    uint32_t texture(const std::string& file, std::array<uint8_t, 4> rgba, bool linear) {
        return texture(file, 16, [rgba](uint32_t, uint32_t) { return rgba; }, linear);
    }
    // A picture of size x size texels. Every quad shows it once.
    uint32_t texture(const std::string& file, uint32_t size, const std::function<std::array<uint8_t, 4>(uint32_t x, uint32_t y)>& color, bool linear);

    // Writes everything and returns the path of the .bmap.
    std::string write();
    std::filesystem::path folder() const { return folder_; }
    bhop::bmap::Texture& file(uint32_t texture) { return textures_[texture]; }

private:
    void writeHalf(const std::string& file, const std::vector<Vec3>& texels);

    std::filesystem::path folder_;
    std::vector<bhop::bmap::Vertex> vertices_;
    std::vector<uint32_t> indices_;
    std::vector<bhop::bmap::Draw> draws_;
    std::vector<bhop::bmap::Texture> textures_;
    std::vector<bhop::bmap::Probe> probes_;
};

}  // namespace test
