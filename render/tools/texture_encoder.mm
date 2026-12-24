#include "texture_encoder.h"

#include <compression.h>
#include <unistd.h>
#include <zlib.h>

#include <atomic>
#include <bit>
#include <cmath>
#include <cstring>
#include <fstream>
#include <optional>
#include <thread>

#include "astcenc.h"
#include "bc5.h"
#include "bc6h.h"
#include "packed_texture.h"
#include "texel_prediction.h"

namespace bhop {
namespace {

using bmap::TextureFormat;
using Bytes = std::vector<uint8_t>;

struct Encoded {
    TextureLayout layout;
    Bytes bytes;  // layout.bytes()
};

uint32_t fullChain(uint32_t width, uint32_t height) { return uint32_t(std::bit_width(std::max(width, height))); }

// ---- 8-bit textures ----

// The largest block that keeps every channel of every mip this close to the original is used, as a peak
// signal-to-noise ratio in decibels. 40 dB are 2.55 steps of 255 on average, 45 dB are 1.43. Reflections
// on polished stone show blocks in the roughness long before blocks in the colour are visible.
constexpr double kFaithfulColor = 40, kFaithfulRoughness = 45;
// Large blocks also turn faint colours grey, which shifts the hue of whole patches. So the average of a
// channel over any field may move by this much of 255 at most.
constexpr double kLargestDrift = 0.5;
constexpr uint32_t kField = 64;  // texels along a side
constexpr uint32_t kSmallestJudged = 64;  // mips below this side are too small to matter
constexpr float kEffort = 95;             // of 100

struct AstcContext {
    astcenc_context* context = nullptr;
    unsigned threads = std::max(std::thread::hardware_concurrency(), 1u);

    AstcContext(astcenc_profile profile, uint32_t blockSize) {
        astcenc_config config{};
        if (astcenc_config_init(profile, blockSize, blockSize, 1, kEffort, 0, &config) != ASTCENC_SUCCESS) return;
        if (astcenc_context_alloc(&config, threads, &context, nullptr) != ASTCENC_SUCCESS) context = nullptr;
    }
    AstcContext(const AstcContext&) = delete;
    ~AstcContext() { astcenc_context_free(context); }

    // Runs `work(thread)` on all threads. True if all succeed.
    bool everywhere(const std::function<astcenc_error(unsigned)>& work) const {
        std::atomic<bool> good = true;
        std::vector<std::thread> pool;
        for (unsigned i = 0; i < threads; ++i) pool.emplace_back([&, i] { if (work(i) != ASTCENC_SUCCESS) good = false; });
        for (std::thread& thread : pool) thread.join();
        return good;
    }
};

// The error of the worst channel of the worst mip.
struct Loss {
    double squares = 0;  // average of the squared differences
    double drift = 0;    // largest difference between the averages of a field

    void include(const uint8_t* a, const uint8_t* b, uint32_t width, uint32_t height, int channels) {
        for (int c = 0; c < channels; ++c) {
            double sumOfSquares = 0;
            for (uint32_t top = 0; top < height; top += kField) {
                for (uint32_t left = 0; left < width; left += kField) {
                    const uint32_t bottom = std::min(top + kField, height), right = std::min(left + kField, width);
                    int64_t sum = 0, sumOfField = 0;
                    for (uint32_t y = top; y < bottom; ++y) {
                        for (uint32_t x = left; x < right; ++x) {
                            const size_t i = (size_t(y) * width + x) * 4 + size_t(c);
                            const int difference = int(a[i]) - b[i];
                            sum += difference;
                            sumOfField += difference * difference;
                        }
                    }
                    sumOfSquares += double(sumOfField);
                    drift = std::max(drift, std::abs(double(sum)) / ((bottom - top) * (right - left)));
                }
            }
            squares = std::max(squares, sumOfSquares / (double(width) * height));
        }
    }
    double decibels() const { return squares == 0 ? 99 : 10 * std::log10(255 * 255 / squares); }
};

std::optional<Loss> encodeAstc(Bytes& texels, const TextureLayout& plain, bool srgb, Encoded& out) {
    AstcContext astc(srgb ? ASTCENC_PRF_LDR_SRGB : ASTCENC_PRF_LDR, out.layout.blockSize);
    if (!astc.context) return {};
    bool opaque = true;
    for (size_t i = 3; i < texels.size(); i += 4) opaque &= texels[i] == 255;
    const astcenc_swizzle stored = {ASTCENC_SWZ_R, ASTCENC_SWZ_G, ASTCENC_SWZ_B, opaque ? ASTCENC_SWZ_1 : ASTCENC_SWZ_A};
    const astcenc_swizzle same = {ASTCENC_SWZ_R, ASTCENC_SWZ_G, ASTCENC_SWZ_B, ASTCENC_SWZ_A};

    out.bytes.resize(out.layout.bytes());
    Loss loss;
    size_t from = 0, to = 0;
    for (uint32_t i = 0; i < plain.levels; ++i) {
        const TextureLayout::Level level = plain.level(i);
        const size_t size = out.layout.level(i).layerBytes;
        void* slice = texels.data() + from;
        astcenc_image image = {level.width, level.height, 1, ASTCENC_TYPE_U8, &slice};
        if (!astc.everywhere([&](unsigned thread) { return astcenc_compress_image(astc.context, &image, &stored, out.bytes.data() + to, size, thread); })) return {};
        astcenc_compress_reset(astc.context);
        if (std::min(level.width, level.height) >= kSmallestJudged || i == 0) {
            Bytes decoded(level.layerBytes);
            void* back = decoded.data();
            image.data = &back;
            if (!astc.everywhere([&](unsigned thread) { return astcenc_decompress_image(astc.context, out.bytes.data() + to, size, &image, &same, thread); })) return {};
            astcenc_decompress_reset(astc.context);
            loss.include(texels.data() + from, decoded.data(), level.width, level.height, opaque ? 3 : 4);
        }
        from += level.layerBytes;
        to += size;
    }
    return loss;
}

bool encodeSmallest(Bytes& texels, const bmap::Texture& info, bool srgb, Encoded& out, std::string& error) {
    const TextureLayout plain = {info.width, info.height, 1, fullChain(info.width, info.height), 1};
    const double faithful = srgb ? kFaithfulColor : kFaithfulRoughness;
    for (const uint32_t blockSize : {8u, 6u, 5u, 4u}) {
        out.layout = plain;
        out.layout.blockSize = blockSize;
        const std::optional<Loss> loss = encodeAstc(texels, plain, srgb, out);
        if (!loss) return error = std::string("cannot encode ") + info.file, false;
        if ((loss->decibels() >= faithful && loss->drift <= kLargestDrift) || blockSize == 4) {
            std::printf("    %u x %u texels per block, %.1f dB, fields off by %.2f\n", blockSize, blockSize, loss->decibels(), loss->drift);
            break;
        }
    }
    return true;
}

void encodeNormals(const Bytes& texels, const bmap::Texture& info, Encoded& out) {
    const TextureLayout plain = {info.width, info.height, 1, fullChain(info.width, info.height), 1};
    out.layout = plain;
    out.layout.blockSize = 4;
    out.bytes.resize(out.layout.bytes());
    const uint8_t* from = texels.data();
    uint8_t* to = out.bytes.data();
    for (uint32_t i = 0; i < plain.levels; ++i) {
        const TextureLayout::Level level = plain.level(i), blocks = out.layout.level(i);
        dispatch_apply(blocks.layerBytes / blocks.rowBytes, DISPATCH_APPLY_AUTO, ^(size_t row) {
            for (size_t column = 0; column < blocks.rowBytes / 16; ++column) {
                uint8_t block[16][4], packed[16];
                for (size_t t = 0; t < 16; ++t) {
                    const size_t x = std::min<size_t>(column * 4 + t % 4, level.width - 1), y = std::min<size_t>(row * 4 + t / 4, level.height - 1);
                    std::memcpy(block[t], from + y * level.rowBytes + x * 4, 4);
                }
                encodeBc5(block, packed);
                std::memcpy(to + row * blocks.rowBytes + column * 16, packed, 16);
            }
        });
        from += level.layerBytes;
        to += blocks.layerBytes;
    }
}

// ---- Skies and lightmaps ----

struct Radiance {
    uint32_t width, height;
    std::vector<simd_half4> texels;
    const simd_half4& at(uint32_t x, uint32_t y) const { return texels[size_t(std::min(y, height - 1)) * width + std::min(x, width - 1)]; }
};

Radiance halved(const Radiance& source) {
    Radiance result = {std::max(source.width / 2, 1u), std::max(source.height / 2, 1u), {}};
    result.texels.resize(size_t(result.width) * result.height);
    simd_half4* const to = result.texels.data();
    const Radiance *from = &source;
    const uint32_t width = result.width;
    dispatch_apply(result.height, DISPATCH_APPLY_AUTO, ^(size_t row) {
        const uint32_t y = uint32_t(row) * 2;
        for (uint32_t x = 0; x < width; ++x) {
            const simd_float4 sum = simd_float(from->at(2 * x, y)) + simd_float(from->at(2 * x + 1, y)) +
                                    simd_float(from->at(2 * x, y + 1)) + simd_float(from->at(2 * x + 1, y + 1));
            to[row * width + x] = simd_half(sum / 4);
        }
    });
    return result;
}

void encodeBlocks(const Radiance& source, const TextureLayout::Level& level, uint8_t* out) {
    const Radiance* const from = &source;
    dispatch_apply(level.layerBytes / level.rowBytes, DISPATCH_APPLY_AUTO, ^(size_t row) {
        for (size_t column = 0; column < level.rowBytes / 16; ++column) {
            simd_half4 texels[16];
            for (uint32_t i = 0; i < 16; ++i) texels[i] = from->at(uint32_t(column) * 4 + i % 4, uint32_t(row) * 4 + i / 4);
            uint8_t block[16];
            encodeBc6h(texels, block);
            std::memcpy(out + row * level.rowBytes + column * 16, block, 16);
        }
    });
}

bool readRadiance(const MapFile& map, uint32_t index, Radiance& out, std::string& error) {
    const bmap::Texture& info = map.textures[index];
    out = {info.width, info.height * info.layers, {}};
    out.texels.resize(size_t(out.width) * out.height);
    std::ifstream file(map.texturePath(index), std::ios::binary);
    if (file.read(reinterpret_cast<char*>(out.texels.data()), std::streamsize(out.texels.size() * sizeof(simd_half4)))) return true;
    return error = "cannot read " + map.texturePath(index).string(), false;
}

bool encodeSky(const MapFile& map, uint32_t index, Encoded& out, std::string& error) {
    const bmap::Texture& info = map.textures[index];
    Radiance radiance;
    if (!readRadiance(map, index, radiance, error)) return false;
    out.layout = {info.width, info.height, 1, fullChain(info.width, info.height), 4};
    out.bytes.resize(out.layout.bytes());
    size_t offset = 0;
    for (uint32_t i = 0; i < out.layout.levels; ++i) {
        if (i > 0) radiance = halved(radiance);
        const TextureLayout::Level level = out.layout.level(i);
        encodeBlocks(radiance, level, out.bytes.data() + offset);
        offset += level.layerBytes;
    }
    return true;
}

// The very words that the game makes of the half floats.
bool encodeLightmap(const MapFile& map, uint32_t index, Encoded& out, std::string& error) {
    const bmap::Texture& info = map.textures[index];
    Radiance radiance;
    if (!readRadiance(map, index, radiance, error)) return false;
    out.layout = {info.width, info.height, info.layers, 1, 1};
    out.bytes.resize(out.layout.bytes());
    auto* const words = reinterpret_cast<uint32_t*>(out.bytes.data());
    for (size_t i = 0; i < radiance.texels.size(); ++i) words[i] = packSharedExponent(simd_float(radiance.texels[i]).xyz);
    return true;
}

// ---- Files ----

Bytes compressed(const uint8_t* chunk, size_t size, const TextureLayout& layout) {
    Bytes planes;
    if (layout.blockSize == 1) {
        planes.resize(size);
        predictTexels(reinterpret_cast<const uint32_t*>(chunk), size / sizeof(uint32_t), layout.width, planes.data());
        chunk = planes.data();
    }
    Bytes out(size);
    const size_t used = compression_encode_buffer(out.data(), size, chunk, size, nullptr, COMPRESSION_LZFSE);
    if (used == 0 || used >= size) return {chunk, chunk + size};
    out.resize(used);
    return out;
}

// Other packers may be looking for the same file, so it appears complete or not at all.
bool writeFile(const std::filesystem::path& path, const Encoded& texture, TextureFormat format, std::string& error) {
    const size_t count = (texture.bytes.size() + bmap::kPackedChunkSize - 1) / bmap::kPackedChunkSize;
    std::vector<Bytes> chunks(count);
    Bytes* const results = chunks.data();
    const Bytes* const bytes = &texture.bytes;
    const TextureLayout* const shape = &texture.layout;
    dispatch_apply(count, DISPATCH_APPLY_AUTO, ^(size_t i) {
        const size_t start = i * bmap::kPackedChunkSize;
        results[i] = compressed(bytes->data() + start, std::min<size_t>(bmap::kPackedChunkSize, bytes->size() - start), *shape);
    });
    const TextureLayout& layout = texture.layout;
    bmap::PackedHeader header = {bmap::kPackedMagic, uint32_t(format), layout.width, layout.height, layout.layers, layout.levels, layout.blockSize, uint32_t(count), 0};
    std::vector<bmap::PackedChunk> table;
    for (const Bytes& chunk : chunks) table.push_back({uint32_t(chunk.size()), uint32_t(crc32_z(0, chunk.data(), chunk.size()))});
    header.checksum = headChecksum(header, table);

    const std::filesystem::path unfinished = path.string() + "." + std::to_string(getpid());
    std::ofstream file(unfinished, std::ios::binary | std::ios::trunc);
    file.write(reinterpret_cast<const char*>(&header), sizeof(header));
    file.write(reinterpret_cast<const char*>(table.data()), std::streamsize(table.size() * sizeof(table[0])));
    for (const Bytes& chunk : chunks) file.write(reinterpret_cast<const char*>(chunk.data()), std::streamsize(chunk.size()));
    file.close();
    std::error_code code;
    if (file) std::filesystem::rename(unfinished, path, code);
    if (!file || code) return error = "cannot write " + path.string(), false;
    return true;
}

}  // namespace

std::unique_ptr<TextureEncoder> TextureEncoder::create(id<MTLDevice> device, std::string& error) {
    auto encoder = std::make_unique<TextureEncoder>();
    encoder->gpu_ = Gpu::create(device, error);
    if (!encoder->gpu_) return nullptr;
    encoder->pipelines_ = {encoder->gpu_->computePipeline(@"importNormals", error), encoder->gpu_->computePipeline(@"reduceNormals", error)};
    if (!encoder->pipelines_.importNormals || !encoder->pipelines_.reduceNormals) return nullptr;
    return encoder;
}

// All mips, four bytes per texel.
Bytes TextureEncoder::texels(const MapFile& map, const TextureSource& source, std::string& error) {
    if (source.format == TextureFormat::Bc5Normal) return buildMips(*gpu_, pipelines_, map, source.index, true, error);
    if (source.normals == bmap::kNoTexture) return buildMips(*gpu_, pipelines_, map, source.index, false, error);
    if (source.index != bmap::kNoTexture && map.textures[source.index].format != uint32_t(TextureFormat::Rgba8Linear)) {
        return error = std::string(map.textures[source.index].file) + " holds roughness, so it must not be sRGB", Bytes();
    }
    const Bytes normals = buildMips(*gpu_, pipelines_, map, source.normals, true, error);
    Bytes result = source.index == bmap::kNoTexture ? Bytes(normals.size(), 255) : buildMips(*gpu_, pipelines_, map, source.index, false, error);
    if (normals.empty() || result.empty()) return {};
    if (normals.size() != result.size()) return error = std::string(map.textures[source.index].file) + " and " + map.textures[source.normals].file + " differ in size", Bytes();
    for (size_t i = 0; i < result.size(); i += 4) result[i + 3] = normals[i + 2];
    return result;
}

bool TextureEncoder::encode(const MapFile& map, const TextureSource& source, const std::filesystem::path& out, std::string& error) {
    Encoded encoded;
    if (source.format == TextureFormat::Bc6hFloat) {
        if (!encodeSky(map, source.index, encoded, error)) return false;
    } else if (source.format == TextureFormat::Rgb9e5Float) {
        if (!encodeLightmap(map, source.index, encoded, error)) return false;
    } else {
        const bmap::Texture& info = map.textures[source.index == bmap::kNoTexture ? source.normals : source.index];
        Bytes plain = texels(map, source, error);
        if (plain.empty()) return false;
        if (source.format == TextureFormat::Bc5Normal) {
            encodeNormals(plain, info, encoded);
        } else if (!encodeSmallest(plain, info, source.format == TextureFormat::AstcSrgb, encoded, error)) {
            return false;
        }
    }
    return writeFile(out, encoded, source.format, error);
}

}  // namespace bhop
