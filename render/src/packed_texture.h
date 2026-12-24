#pragma once
// Reads the packed texture files that bmap.h describes.
#include <filesystem>
#include <optional>
#include <string>
#include <vector>

#include "bhop/bmap.h"

namespace bhop {

inline bool isPacked(const bmap::Texture& texture) { return texture.format >= uint32_t(bmap::TextureFormat::AstcSrgb); }

// Where the texels of a texture lie in memory, in the order bmap.h gives.
struct TextureLayout {
    struct Level {
        uint32_t width, height;
        size_t rowBytes;    // of one row of blocks
        size_t layerBytes;
    };
    uint32_t width, height, layers, levels;
    uint32_t blockSize;  // 1 for 32-bit texels, else the side of a 16-byte block

    Level level(uint32_t index) const;
    size_t bytes() const;
};

struct PackedTexture {
    std::filesystem::path path;
    TextureLayout layout{};
    std::vector<bmap::PackedChunk> chunks;
    std::vector<uint64_t> offsets;  // of the chunks in the file
};

uint32_t headChecksum(bmap::PackedHeader header, const std::vector<bmap::PackedChunk>& chunks);

// Reads the head of a file and checks that it is complete and holds what the map says.
std::optional<PackedTexture> openPackedTexture(const std::filesystem::path& path, const bmap::Texture& expected, std::string& error);

// Writes a chunk to its place in the layout.bytes() at `out`. Chunks can be unpacked at the same time.
bool unpackChunk(const PackedTexture& texture, size_t chunk, uint8_t* out, std::string& error);

}  // namespace bhop
