#pragma once
// Encodes the textures of a built map and writes them as packed texture files.
#include <filesystem>
#include <string>

#include "gpu.h"
#include "map_file.h"
#include "textures.h"

namespace bhop {

// What a packed texture is made of.
struct TextureSource {
    uint32_t index;                           // into MapFile::textures. kNoTexture: all white
    uint32_t normals = bmap::kNoTexture;      // a normal map whose slope deviation goes into alpha
    bmap::TextureFormat format;               // one of the packed ones
    bool operator==(const TextureSource&) const = default;
};

class TextureEncoder {
public:
    static std::unique_ptr<TextureEncoder> create(id<MTLDevice> device, std::string& error);

    bool encode(const MapFile& map, const TextureSource& source, const std::filesystem::path& out, std::string& error);

private:
    std::vector<uint8_t> texels(const MapFile& map, const TextureSource& source, std::string& error);

    std::unique_ptr<Gpu> gpu_;
    TexturePipelines pipelines_{};
};

}  // namespace bhop
