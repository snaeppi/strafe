#pragma once
// Reads the rendering half of a .bmap and checks everything the renderer will index with.
#include <filesystem>
#include <optional>
#include <span>
#include <string>
#include <vector>

#include "bhop/bmap.h"
#include "packed_texture.h"

namespace bhop {

struct MapFile {
    std::filesystem::path folder;
    std::vector<char> bytes;  // the spans point into it
    bmap::Meta meta{};
    bmap::Environment environment{};
    std::span<const bmap::Vertex> vertices;
    std::span<const uint32_t> indices;
    std::span<const bmap::Draw> draws;
    std::span<const bmap::Material> materials;
    std::span<const bmap::Texture> textures;
    std::vector<std::optional<PackedTexture>> packed;  // parallel to `textures`, for those in use that are packed
    std::span<const bmap::Probe> probes;
    std::span<const bmap::Node> nodes;
    std::span<const uint32_t> seen;
    std::span<const Plane> planes;
    std::span<const bmap::Brush> brushes;

    std::filesystem::path texturePath(uint32_t index) const { return folder / textures[index].file; }
};

inline bool hasBc5Normals(const MapFile& map, const bmap::Material& material) {
    return material.normalTexture != bmap::kNoTexture && map.textures[material.normalTexture].format == uint32_t(bmap::TextureFormat::Bc5Normal);
}

std::optional<MapFile> readMapFile(const std::string& path, std::string& error);

}  // namespace bhop
