#include "packed_texture.h"

#include <compression.h>
#include <fcntl.h>
#include <unistd.h>
#include <zlib.h>

#include <algorithm>
#include <bit>
#include <cstring>

#include "texel_prediction.h"

namespace bhop {
namespace {

using namespace bmap;

struct File {
    int descriptor;
    explicit File(const std::filesystem::path& path) : descriptor(open(path.c_str(), O_RDONLY | O_CLOEXEC)) {}
    File(const File&) = delete;
    ~File() { if (descriptor >= 0) close(descriptor); }

    bool read(void* out, size_t size, uint64_t offset) const {
        auto* to = static_cast<char*>(out);
        while (size > 0) {
            const ssize_t got = pread(descriptor, to, size, off_t(offset));
            if (got <= 0) return false;
            to += got;
            size -= size_t(got);
            offset += uint64_t(got);
        }
        return true;
    }
};

bool isBlockSize(const PackedHeader& header) {
    const uint32_t size = header.blockSize;
    switch (TextureFormat(header.format)) {
        case TextureFormat::AstcSrgb:
        case TextureFormat::AstcLinear: return size == 4 || size == 5 || size == 6 || size == 8;
        case TextureFormat::Bc5Normal:
        case TextureFormat::Bc6hFloat: return size == 4;
        case TextureFormat::Rgb9e5Float: return size == 1;
        default: return false;
    }
}

bool isAsExpected(const PackedHeader& header, const Texture& expected) {
    return header.magic == kPackedMagic && header.format == expected.format && header.width == expected.width &&
           header.height == expected.height && header.layers == expected.layers && header.levels > 0 &&
           header.levels <= uint32_t(std::bit_width(std::max(header.width, header.height))) && isBlockSize(header);
}

size_t unpackedSize(const PackedTexture& texture, size_t chunk) {
    return std::min<size_t>(kPackedChunkSize, texture.layout.bytes() - chunk * kPackedChunkSize);
}

// Empty if the chunk is damaged.
std::vector<uint8_t> readChunk(const File& file, uint64_t offset, PackedChunk chunk, size_t size) {
    std::vector<uint8_t> stored(chunk.size);
    if (!file.read(stored.data(), stored.size(), offset)) return {};
    if (crc32_z(0, stored.data(), stored.size()) != chunk.checksum) return {};
    if (stored.size() == size) return stored;
    // The decoder says nothing if there is more to come, so it gets room for one byte too many.
    std::vector<uint8_t> bytes(size + 1);
    if (compression_decode_buffer(bytes.data(), bytes.size(), stored.data(), stored.size(), nullptr, COMPRESSION_LZFSE) != size) return {};
    return bytes;
}

}  // namespace

TextureLayout::Level TextureLayout::level(uint32_t index) const {
    const uint32_t across = std::max(width >> index, 1u), down = std::max(height >> index, 1u);
    const size_t rowBytes = size_t(across + blockSize - 1) / blockSize * (blockSize == 1 ? 4 : 16);
    return {across, down, rowBytes, rowBytes * ((down + blockSize - 1) / blockSize)};
}

size_t TextureLayout::bytes() const {
    size_t sum = 0;
    for (uint32_t i = 0; i < levels; ++i) sum += level(i).layerBytes * layers;
    return sum;
}

uint32_t headChecksum(PackedHeader header, const std::vector<PackedChunk>& chunks) {
    header.checksum = 0;
    const uLong sum = crc32_z(0, reinterpret_cast<const Bytef*>(&header), sizeof(header));
    return uint32_t(crc32_z(sum, reinterpret_cast<const Bytef*>(chunks.data()), chunks.size() * sizeof(PackedChunk)));
}

std::optional<PackedTexture> openPackedTexture(const std::filesystem::path& path, const Texture& expected, std::string& error) {
    const auto refuse = [&](const char* why) {
        error = path.string() + why;
        return std::nullopt;
    };
    const File file(path);
    if (file.descriptor < 0) return refuse(" cannot be opened");
    PackedHeader header{};
    if (!file.read(&header, sizeof(header), 0)) return refuse(" is cut short");
    if (!isAsExpected(header, expected)) return refuse(" is not the packed texture its map expects");
    PackedTexture texture{path, {header.width, header.height, header.layers, header.levels, header.blockSize}, {}, {}};
    if (header.chunkCount != (texture.layout.bytes() + kPackedChunkSize - 1) / kPackedChunkSize) return refuse(" is damaged");
    texture.chunks.resize(header.chunkCount);
    const size_t tableBytes = texture.chunks.size() * sizeof(PackedChunk);
    if (!file.read(texture.chunks.data(), tableBytes, sizeof(PackedHeader))) return refuse(" is cut short");
    if (headChecksum(header, texture.chunks) != header.checksum) return refuse(" is damaged");

    uint64_t end = sizeof(PackedHeader) + tableBytes;
    for (size_t i = 0; i < texture.chunks.size(); ++i) {
        if (texture.chunks[i].size > unpackedSize(texture, i)) return refuse(" is damaged");
        texture.offsets.push_back(end);
        end += texture.chunks[i].size;
    }
    const off_t size = lseek(file.descriptor, 0, SEEK_END);
    if (size < 0 || uint64_t(size) != end) return refuse(" does not have the size its header says");
    return texture;
}

bool unpackChunk(const PackedTexture& texture, size_t chunk, uint8_t* out, std::string& error) {
    const size_t size = unpackedSize(texture, chunk);
    const File file(texture.path);
    const std::vector<uint8_t> bytes = readChunk(file, texture.offsets[chunk], texture.chunks[chunk], size);
    if (bytes.empty()) return error = texture.path.string() + " is damaged", false;
    out += chunk * kPackedChunkSize;
    if (texture.layout.blockSize == 1) {
        restoreTexels(bytes.data(), size / sizeof(uint32_t), texture.layout.width, reinterpret_cast<uint32_t*>(out));
    } else {
        std::memcpy(out, bytes.data(), size);
    }
    return true;
}

}  // namespace bhop
