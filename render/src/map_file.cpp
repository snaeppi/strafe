#include "map_file.h"

#include <cmath>
#include <cstring>
#include <fstream>

namespace bhop {
namespace {

using namespace bmap;

struct Reader {
    const std::vector<char>& bytes;
    std::span<const ChunkEntry> entries;
    std::string& error;

    bool fail(const std::string& what) const {
        error = what;
        return false;
    }

    template <typename T>
    bool chunk(const char (&name)[5], std::span<const T>& out, uint32_t minimum = 0, uint32_t maximum = UINT32_MAX) const {
        for (const ChunkEntry& entry : entries) {
            if (entry.tag != tag(name)) continue;
            const bool inside = entry.offset <= bytes.size() && entry.size <= bytes.size() - entry.offset;
            if (!inside || entry.offset % 4 != 0 || entry.size != uint64_t(entry.count) * sizeof(T)) {
                return fail(std::string("chunk ") + name + " is damaged");
            }
            out = {reinterpret_cast<const T*>(bytes.data() + entry.offset), entry.count};
            break;
        }
        if (out.size() < minimum || out.size() > maximum) {
            return fail(std::string("chunk ") + name + (out.empty() ? " is missing" : " has the wrong number of entries"));
        }
        return true;
    }
};

bool isFinite(Vec3 v) { return std::isfinite(v.x) && std::isfinite(v.y) && std::isfinite(v.z); }

bool checkGeometry(const MapFile& map, std::string& error) {
    for (const bmap::Vertex& v : map.vertices) {
        if (!isFinite(v.position) || !isFinite(v.normal)) return error = "a vertex is not finite", false;
    }
    for (uint32_t index : map.indices) {
        if (index >= map.vertices.size()) return error = "an index points past the vertices", false;
    }
    for (const Draw& draw : map.draws) {
        if (draw.indexCount % 3 != 0 || uint64_t(draw.firstIndex) + draw.indexCount > map.indices.size()) {
            return error = "a draw points past the indices", false;
        }
        if (draw.material >= map.materials.size()) return error = "a draw uses a missing material", false;
    }
    for (const Brush& brush : map.brushes) {
        if (uint64_t(brush.firstPlane) + brush.planeCount > map.planes.size()) {
            return error = "a brush points past the planes", false;
        }
    }
    return true;
}

bool checkVisibility(const MapFile& map, std::string& error) {
    const size_t words = (map.draws.size() + 31) / 32, clusters = map.seen.size() / words;
    bool ok = map.nodes.empty() == map.seen.empty() && map.seen.size() % words == 0;
    for (size_t i = 0; i < map.nodes.size(); ++i) {
        const Node& node = map.nodes[i];
        ok = ok && isFinite(node.plane.n) && std::isfinite(node.plane.d);
        for (const int64_t child : node.child) {
            ok = ok && (child >= 0 ? size_t(child) > i && size_t(child) < map.nodes.size() : -2 - child < int64_t(clusters));
        }
    }
    if (!ok) error = "the visibility data is damaged";
    return ok;
}

enum class Role { Color, Normal, Radiance };

bool suits(uint32_t format, Role role) {
    switch (TextureFormat(format)) {
        case TextureFormat::Rgba8Srgb:
        case TextureFormat::Rgba8Linear: return role != Role::Radiance;
        case TextureFormat::AstcSrgb:
        case TextureFormat::AstcLinear: return role == Role::Color;
        case TextureFormat::Bc5Normal: return role == Role::Normal;
        case TextureFormat::Rgba16Float:
        case TextureFormat::Bc6hFloat:
        case TextureFormat::Rgb9e5Float: return role == Role::Radiance;
    }
    return false;
}

// Inside the map's folder or a folder next to it.
bool staysWithMaps(const std::filesystem::path& file) {
    if (file.empty() || file.is_absolute() || !file.has_filename()) return false;
    bool first = true;
    for (const auto& part : file) {
        if (part == ".." && !first) return false;
        first = false;
    }
    return true;
}

bool checkTexture(MapFile& map, uint32_t index, Role role, uint32_t layers, const char* use, std::string& error) {
    if (index == kNoTexture) return true;
    if (index >= map.textures.size()) return error = std::string("missing texture used as ") + use, false;
    const Texture& texture = map.textures[index];
    const std::string name = texture.file;
    if (!suits(texture.format, role) || texture.layers != layers) return error = name + " has the wrong format to be used as " + use, false;
    if (texture.width == 0 || texture.height == 0 || texture.width > 16384 || texture.height > 16384) {
        return error = name + " has an unusable size", false;
    }
    if (isPacked(texture)) {
        if (!map.packed[index]) map.packed[index] = openPackedTexture(map.texturePath(index), texture, error);
        return map.packed[index].has_value();
    }
    std::error_code code;
    const auto size = std::filesystem::file_size(map.texturePath(index), code);
    if (code) return error = "cannot read " + map.texturePath(index).string(), false;
    if (role == Role::Radiance && size != uint64_t(texture.width) * texture.height * layers * 8) {
        return error = name + " does not have the size its header says", false;
    }
    return true;
}

bool checkTextures(MapFile& map, std::string& error) {
    map.packed.resize(map.textures.size());
    for (const Texture& texture : map.textures) {
        if (!std::memchr(texture.file, 0, sizeof(texture.file))) return error = "a texture name is not terminated", false;
        if (texture.format > uint32_t(TextureFormat::Rgb9e5Float)) return error = "a texture has an unknown format", false;
        if (!staysWithMaps(texture.file)) return error = "a texture lies outside the maps", false;
    }
    for (const Material& material : map.materials) {
        if (!checkTexture(map, material.baseColorTexture, Role::Color, 1, "base colour", error)) return false;
        if (!checkTexture(map, material.normalTexture, Role::Normal, 1, "normal map", error)) return false;
        if (!checkTexture(map, material.ormTexture, Role::Color, 1, "roughness", error)) return false;
        if (!checkTexture(map, material.emissiveTexture, Role::Color, 1, "emission", error)) return false;
        if (hasBc5Normals(map, material) && (material.ormTexture == kNoTexture || map.textures[material.ormTexture].format != uint32_t(TextureFormat::AstcLinear))) {
            return error = "a material lacks the texture with the deviation of its normals", false;
        }
    }
    if (map.environment.skyTexture == kNoTexture) return error = "the map has no sky", false;
    return checkTexture(map, map.environment.skyTexture, Role::Radiance, 1, "sky", error) &&
           checkTexture(map, map.environment.lightmapTexture, Role::Radiance, 3, "lightmap", error);
}

}  // namespace

std::optional<MapFile> readMapFile(const std::string& path, std::string& error) {
    MapFile map;
    map.folder = std::filesystem::path(path).parent_path();
    std::ifstream file(path, std::ios::binary | std::ios::ate);
    if (!file) return error = "cannot open " + path, std::nullopt;
    map.bytes.resize(size_t(file.tellg()));
    file.seekg(0);
    if (!file.read(map.bytes.data(), std::streamsize(map.bytes.size()))) return error = "cannot read " + path, std::nullopt;

    FileHeader header{};
    if (map.bytes.size() < sizeof(header)) return error = path + " is not a map", std::nullopt;
    std::memcpy(&header, map.bytes.data(), sizeof(header));
    if (header.magic != kMagic) return error = path + " is not a map", std::nullopt;
    if (header.version != kVersion) return error = path + " has an unsupported version", std::nullopt;
    if (sizeof(header) + uint64_t(header.chunkCount) * sizeof(ChunkEntry) > map.bytes.size()) {
        return error = path + " is cut short", std::nullopt;
    }

    const Reader reader{map.bytes, {reinterpret_cast<const ChunkEntry*>(map.bytes.data() + sizeof(header)), header.chunkCount}, error};
    std::span<const Meta> meta;
    std::span<const Environment> environment;
    const bool complete = reader.chunk("META", meta, 1, 1) && reader.chunk("ENVI", environment, 1, 1) &&
                          reader.chunk("VERT", map.vertices, 3) && reader.chunk("INDX", map.indices, 3) &&
                          reader.chunk("DRAW", map.draws, 1) && reader.chunk("MATL", map.materials, 1) &&
                          reader.chunk("TEXR", map.textures, 1) && reader.chunk("PROB", map.probes, 0, 254) &&
                          reader.chunk("PLAN", map.planes) && reader.chunk("BRSH", map.brushes) &&
                          reader.chunk("NODE", map.nodes) && reader.chunk("SEEN", map.seen);
    if (complete) {
        map.meta = meta[0];
        map.environment = environment[0];
    }
    if (!complete || !checkGeometry(map, error) || !checkVisibility(map, error) || !checkTextures(map, error)) {
        error = path + ": " + error;
        return std::nullopt;
    }
    return map;
}

}  // namespace bhop
