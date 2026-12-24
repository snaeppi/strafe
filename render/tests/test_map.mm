#include "test_map.h"

#import <CoreGraphics/CoreGraphics.h>
#import <Foundation/Foundation.h>
#import <ImageIO/ImageIO.h>

#include <atomic>
#include <cmath>
#include <cstring>
#include <fstream>
#include <span>

#include <unistd.h>

namespace test {
namespace {

using namespace bhop::bmap;

constexpr uint32_t kSkyWidth = 64, kSkyHeight = 32, kLightmapSize = 8;

Texture halfTexture(const char* file, uint32_t width, uint32_t height, uint32_t layers) {
    Texture texture{.width = width, .height = height, .layers = layers, .format = uint32_t(TextureFormat::Rgba16Float)};
    std::strncpy(texture.file, file, sizeof(texture.file) - 1);
    return texture;
}

class ChunkWriter {
public:
    template <typename T>
    void add(const char (&name)[5], std::span<const T> items) {
        payload_.resize((payload_.size() + 15) & ~size_t(15));
        entries_.push_back({tag(name), uint32_t(items.size()), payload_.size(), items.size_bytes()});
        const auto* bytes = reinterpret_cast<const char*>(items.data());
        payload_.insert(payload_.end(), bytes, bytes + items.size_bytes());
    }
    void write(const std::filesystem::path& path) {
        const FileHeader header = {kMagic, kVersion, uint32_t(entries_.size()), 0};
        const size_t start = (sizeof(header) + entries_.size() * sizeof(ChunkEntry) + 15) & ~size_t(15);
        for (ChunkEntry& entry : entries_) entry.offset += start;
        std::vector<char> head(start);
        std::memcpy(head.data(), &header, sizeof(header));
        std::memcpy(head.data() + sizeof(header), entries_.data(), entries_.size() * sizeof(ChunkEntry));
        std::ofstream file(path, std::ios::binary | std::ios::trunc);
        file.write(head.data(), std::streamsize(head.size()));
        file.write(payload_.data(), std::streamsize(payload_.size()));
    }

private:
    std::vector<ChunkEntry> entries_;
    std::vector<char> payload_;
};

}  // namespace

TestMap::TestMap() {
    static std::atomic<int> count = 0;
    folder_ = std::filesystem::temp_directory_path() / ("bhop-render-" + std::to_string(getpid()) + "-" + std::to_string(count++));
    std::filesystem::create_directories(folder_);
    environment.sunDirection = {0, 0, 1};
    environment.sunAngularRadius = 0.0046f;
    environment.exposure = 1;
    environment.waterHeight = -1e9f;
    environment.lightmapTexture = kNoTexture;
    textures_.push_back(halfTexture("sky.rgba16f", kSkyWidth, kSkyHeight, 1));
    sky([](Vec3) { return Vec3{}; });
}

TestMap::~TestMap() { std::filesystem::remove_all(folder_); }

uint32_t TestMap::material(Vec3 color, Vec3 emissive) {
    Material material{.baseColor = {color.x, color.y, color.z, 1}, .emissive = {emissive.x, emissive.y, emissive.z}, .roughness = 1, .normalScale = 1};
    material.baseColorTexture = material.normalTexture = material.ormTexture = material.emissiveTexture = kNoTexture;
    materials.push_back(material);
    return uint32_t(materials.size() - 1);
}

std::span<Vertex> TestMap::quad(uint32_t material, Vec3 origin, Vec3 u, Vec3 v) {
    const Vec3 normal = normalize(cross(u, v)), tangent = normalize(u);
    const uint32_t first = uint32_t(vertices_.size());
    const Vec3 corners[4] = {origin, origin + u, origin + u + v, origin + v};
    for (int i = 0; i < 4; ++i) {
        const float across = i == 1 || i == 2, along = i >= 2;
        vertices_.push_back({corners[i], normal, {tangent.x, tangent.y, tangent.z, 1}, {across, along}, {0.5f, 0.5f}});
    }
    Draw draw{.firstIndex = uint32_t(indices_.size()), .indexCount = 6, .material = material};
    draw.bounds = {min(min(corners[0], corners[1]), min(corners[2], corners[3])), max(max(corners[0], corners[1]), max(corners[2], corners[3]))};
    draws_.push_back(draw);
    for (const uint32_t i : {0u, 1u, 2u, 0u, 2u, 3u}) indices_.push_back(first + i);
    return std::span(vertices_).last(4);
}

void TestMap::curvedFloor(uint32_t material, float reach, float stripWidth, const std::function<float(float x)>& height) {
    const auto normalAt = [&](float x) { return normalize(Vec3{height(x - 1) - height(x + 1), 0, 2}); };
    for (float x = -reach; x < reach; x += stripWidth) {
        const Vec3 origin = {x, -reach, height(x)};
        quad(material, origin, Vec3{x + stripWidth, -reach, height(x + stripWidth)} - origin, {0, 2 * reach, 0});
        for (size_t i = vertices_.size() - 4; i < vertices_.size(); ++i) vertices_[i].normal = normalAt(vertices_[i].position.x);
    }
}

void TestMap::box(const std::array<uint32_t, 6>& sides, Vec3 low, Vec3 high, bool inwards) {
    const Vec3 size = high - low, x = {size.x, 0, 0}, y = {0, size.y, 0}, z = {0, 0, size.z};
    const auto side = [&](uint32_t index, Vec3 origin, Vec3 u, Vec3 v) { inwards ? quad(sides[index], origin, v, u) : quad(sides[index], origin, u, v); };
    side(0, low + x, y, z);  // +x
    side(1, low, z, y);      // -x
    side(2, low + y, z, x);  // +y
    side(3, low, x, z);      // -y
    side(4, low + z, x, y);  // +z
    side(5, low, y, x);      // -z
}

void TestMap::sky(const std::function<Vec3(Vec3)>& color) {
    std::vector<Vec3> texels;
    for (uint32_t row = 0; row < kSkyHeight; ++row) {
        for (uint32_t column = 0; column < kSkyWidth; ++column) {
            // bmap.h: u = 0.5 looks along +x, u grows towards -y, v = 0 is straight up.
            const float around = (0.5f - (float(column) + 0.5f) / kSkyWidth) * 2 * float(M_PI);
            const float fromTop = (float(row) + 0.5f) / kSkyHeight * float(M_PI);
            texels.push_back(color({std::sin(fromTop) * std::cos(around), std::sin(fromTop) * std::sin(around), std::cos(fromTop)}));
        }
    }
    writeHalf("sky.rgba16f", texels);
}

void TestMap::lightmap(const std::array<Vec3, 3>& layers) {
    std::vector<Vec3> texels;
    for (const Vec3 layer : layers) texels.insert(texels.end(), kLightmapSize * kLightmapSize, layer);
    writeHalf("lightmap.rgba16f", texels);
    environment.lightmapTexture = uint32_t(textures_.size());
    textures_.push_back(halfTexture("lightmap.rgba16f", kLightmapSize, kLightmapSize, 3));
}

uint32_t TestMap::texture(const std::string& file, uint32_t size, const std::function<std::array<uint8_t, 4>(uint32_t, uint32_t)>& color, bool linear) {
    std::vector<uint8_t> bytes;
    for (uint32_t i = 0; i < size * size; ++i) {
        const std::array<uint8_t, 4> rgba = color(i % size, i / size);
        bytes.insert(bytes.end(), rgba.begin(), rgba.end());
    }
    CGColorSpaceRef space = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
    CGDataProviderRef provider = CGDataProviderCreateWithData(nullptr, bytes.data(), bytes.size(), nullptr);
    CGImageRef image = CGImageCreate(size, size, 8, 32, size * 4, space, CGBitmapInfo(kCGImageAlphaLast), provider, nullptr, false, kCGRenderingIntentDefault);
    NSURL* url = [NSURL fileURLWithPath:@((folder_ / file).c_str())];
    CGImageDestinationRef destination = CGImageDestinationCreateWithURL((__bridge CFURLRef)url, CFSTR("public.png"), 1, nullptr);
    CGImageDestinationAddImage(destination, image, nullptr);
    CGImageDestinationFinalize(destination);
    CFRelease(destination);
    CGImageRelease(image);
    CGDataProviderRelease(provider);
    CGColorSpaceRelease(space);

    Texture texture{.width = size, .height = size, .layers = 1, .format = uint32_t(linear ? TextureFormat::Rgba8Linear : TextureFormat::Rgba8Srgb)};
    std::strncpy(texture.file, file.c_str(), sizeof(texture.file) - 1);
    textures_.push_back(texture);
    return uint32_t(textures_.size() - 1);
}

void TestMap::writeHalf(const std::string& file, const std::vector<Vec3>& texels) {
    std::vector<__fp16> halves;
    for (const Vec3 texel : texels) {
        for (const float value : {texel.x, texel.y, texel.z, 1.0f}) halves.push_back(__fp16(value));
    }
    std::ofstream(folder_ / file, std::ios::binary | std::ios::trunc)
        .write(reinterpret_cast<const char*>(halves.data()), std::streamsize(halves.size() * sizeof(__fp16)));
}

std::string TestMap::write() {
    Meta meta{};
    meta.bounds = draws_.front().bounds;
    for (const Draw& draw : draws_) meta.bounds = {min(meta.bounds.min, draw.bounds.min), max(meta.bounds.max, draw.bounds.max)};
    ChunkWriter writer;
    writer.add("META", std::span<const Meta>(&meta, 1));
    writer.add("ENVI", std::span<const Environment>(&environment, 1));
    writer.add("VERT", std::span<const Vertex>(vertices_));
    writer.add("INDX", std::span<const uint32_t>(indices_));
    writer.add("DRAW", std::span<const Draw>(draws_));
    writer.add("MATL", std::span<const Material>(materials));
    writer.add("TEXR", std::span<const Texture>(textures_));
    writer.add("PROB", std::span<const Probe>(probes_));
    if (!nodes.empty()) writer.add("NODE", std::span<const Node>(nodes));
    if (!seen.empty()) writer.add("SEEN", std::span<const uint32_t>(seen));
    const std::filesystem::path path = folder_ / "map.bmap";
    writer.write(path);
    return path.string();
}

}  // namespace test
