#include "textures.h"

#import <Accelerate/Accelerate.h>
#import <ImageIO/ImageIO.h>

#include <algorithm>
#include <bit>
#include <cstring>
#include <mutex>

namespace bhop {
namespace {

using bmap::TextureFormat;

// One use of one texture file.
struct Job {
    uint32_t index;
    bool normalMap;
    const PackedTexture* packed;  // nullptr if the file is not
    TextureLayout staged;  // what the file gives. The GPU adds the mips that are missing
    uint32_t levels;
    size_t stagingOffset;
};

// CPU memory for texels waiting for upload. Unpacked normal maps need six times as much on the GPU
// while their mips are built, so this also limits the peak there.
constexpr size_t kStagingLimit = size_t(160) << 20;

// The four channels exactly as stored: no colour matching, no premultiplication.
bool decodePng(const std::string& path, const bmap::Texture& info, uint8_t* out, std::string& error) {
    NSURL* url = [NSURL fileURLWithPath:@(path.c_str())];
    CGImageSourceRef source = CGImageSourceCreateWithURL((__bridge CFURLRef)url, nullptr);
    CGImageRef image = source ? CGImageSourceCreateImageAtIndex(source, 0, nullptr) : nullptr;
    if (source) CFRelease(source);
    if (!image) return error = "cannot decode " + path, false;

    bool good = CGImageGetWidth(image) == info.width && CGImageGetHeight(image) == info.height;
    if (!good) {
        error = path + " does not have the size its header says";
    } else {
        CGColorSpaceRef own = CGImageGetColorSpace(image);
        CGColorSpaceRef space = own && CGColorSpaceGetModel(own) == kCGColorSpaceModelRGB
                                    ? CGColorSpaceRetain(own) : CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
        vImage_CGImageFormat format = {8, 32, space, CGBitmapInfo(kCGImageAlphaLast) | kCGBitmapByteOrder32Big, 0, nullptr, kCGRenderingIntentDefault};
        vImage_Buffer buffer = {out, info.height, info.width, size_t(info.width) * 4};
        good = vImageBuffer_InitWithCGImage(&buffer, &format, nullptr, image, kvImageNoAllocate) == kvImageNoError;
        if (!good) error = "cannot convert " + path;
        CGColorSpaceRelease(space);
    }
    CGImageRelease(image);
    return good;
}

bool readRaw(const std::filesystem::path& path, void* out, size_t size, std::string& error) {
    FILE* file = std::fopen(path.c_str(), "rb");
    const bool good = file && std::fread(out, 1, size, file) == size;
    if (file) std::fclose(file);
    if (!good) error = "cannot read " + path.string();
    return good;
}

// Raw half floats, turned into a shared exponent: half the size at no visible loss.
bool readRadiance(const std::string& path, const bmap::Texture& info, uint32_t* out, std::string& error) {
    const size_t rows = size_t(info.height) * info.layers, width = info.width;
    std::vector<simd_half4> source(rows * width);
    if (!readRaw(path, source.data(), source.size() * sizeof(simd_half4), error)) return false;
    const simd_half4* const from = source.data();
    dispatch_apply(rows, DISPATCH_APPLY_AUTO, ^(size_t row) {
        for (size_t i = row * width; i < (row + 1) * width; ++i) out[i] = packSharedExponent(simd_float(from[i]).xyz);
    });
    return true;
}

// What one thread reads: a chunk of a packed file, or all of another one.
struct Piece {
    const Job* job;
    size_t chunk;
};

bool readPiece(const MapFile& map, Piece piece, uint8_t* out, std::string& error) {
    const Job& job = *piece.job;
    if (job.packed) return unpackChunk(*job.packed, piece.chunk, out, error);
    const bmap::Texture& info = map.textures[job.index];
    const std::string path = map.texturePath(job.index).string();
    return info.format == uint32_t(TextureFormat::Rgba16Float) ? readRadiance(path, info, reinterpret_cast<uint32_t*>(out), error)
                                                               : decodePng(path, info, out, error);
}

MTLPixelFormat pixelFormat(const bmap::Texture& info, bool normalMap, uint32_t blockSize) {
    const bool srgb = info.format == uint32_t(TextureFormat::AstcSrgb);
    switch (TextureFormat(info.format)) {
        case TextureFormat::Rgba8Srgb: return normalMap ? MTLPixelFormatRGBA8Unorm : MTLPixelFormatRGBA8Unorm_sRGB;
        case TextureFormat::Rgba8Linear: return MTLPixelFormatRGBA8Unorm;
        case TextureFormat::Bc5Normal: return MTLPixelFormatBC5_RGUnorm;
        case TextureFormat::Bc6hFloat: return MTLPixelFormatBC6H_RGBUfloat;
        case TextureFormat::Rgba16Float:
        case TextureFormat::Rgb9e5Float: return MTLPixelFormatRGB9E5Float;
        case TextureFormat::AstcSrgb:
        case TextureFormat::AstcLinear: break;
    }
    switch (blockSize) {
        case 4: return srgb ? MTLPixelFormatASTC_4x4_sRGB : MTLPixelFormatASTC_4x4_LDR;
        case 5: return srgb ? MTLPixelFormatASTC_5x5_sRGB : MTLPixelFormatASTC_5x5_LDR;
        case 6: return srgb ? MTLPixelFormatASTC_6x6_sRGB : MTLPixelFormatASTC_6x6_LDR;
        default: return srgb ? MTLPixelFormatASTC_8x8_sRGB : MTLPixelFormatASTC_8x8_LDR;
    }
}

id<MTLTexture> newTexture(const Gpu& gpu, MTLPixelFormat format, uint32_t width, uint32_t height, uint32_t layers, uint32_t levels,
                          MTLTextureUsage usage, bool lossy, NSString* label) {
    MTLTextureDescriptor* descriptor = [MTLTextureDescriptor new];
    descriptor.textureType = layers > 1 ? MTLTextureType2DArray : MTLTextureType2D;
    descriptor.pixelFormat = format;
    descriptor.width = width;
    descriptor.height = height;
    descriptor.arrayLength = layers;
    descriptor.mipmapLevelCount = levels;
    descriptor.storageMode = MTLStorageModePrivate;
    descriptor.usage = usage;
    if (lossy) descriptor.compressionType = MTLTextureCompressionTypeLossy;
    id<MTLTexture> texture = [gpu.device newTextureWithDescriptor:descriptor];
    texture.label = label;
    return texture;
}

id<MTLTexture> levelView(id<MTLTexture> texture, NSUInteger level) {
    return [texture newTextureViewWithPixelFormat:texture.pixelFormat textureType:MTLTextureType2D
                                           levels:NSMakeRange(level, 1) slices:NSMakeRange(0, 1)];
}

struct Upload {
    Gpu& gpu;
    const TexturePipelines& pipelines;
    id<MTLBuffer> staging;
    id<MTLResidencySet> residency;
    NSMutableArray* scratch = [NSMutableArray array];

    void copyFromStaging(id<MTL4ComputeCommandEncoder> encoder, const Job& job, id<MTLTexture> target) {
        size_t offset = job.stagingOffset;
        for (uint32_t i = 0; i < job.staged.levels; ++i) {
            const TextureLayout::Level level = job.staged.level(i);
            for (uint32_t layer = 0; layer < job.staged.layers; ++layer, offset += level.layerBytes) {
                [encoder copyFromBuffer:staging sourceOffset:offset sourceBytesPerRow:level.rowBytes sourceBytesPerImage:level.layerBytes
                             sourceSize:MTLSizeMake(level.width, level.height, 1) toTexture:target destinationSlice:layer
                       destinationLevel:i destinationOrigin:MTLOriginMake(0, 0, 0)];
            }
        }
    }

    // Lower levels hold averaged normals plus how much they disagreed.
    void encodeNormalMap(id<MTL4ComputeCommandEncoder> encoder, id<MTL4ArgumentTable> table, const Job& job, id<MTLTexture> target) {
        const uint32_t width = uint32_t(target.width), height = uint32_t(target.height);
        const MTLTextureUsage usage = MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite;
        id<MTLTexture> source = newTexture(gpu, MTLPixelFormatRGBA8Unorm, width, height, 1, 1, MTLTextureUsageShaderRead, false, @"normal source");
        id<MTLTexture> average = newTexture(gpu, MTLPixelFormatRGBA16Float, width, height, 1, job.levels, usage, false, @"normal average");
        id<MTLTexture> packed = newTexture(gpu, MTLPixelFormatRGBA8Unorm, width, height, 1, job.levels, usage, false, @"normal packed");
        for (id<MTLTexture> texture in @[source, average, packed]) {
            [residency addAllocation:texture];
            [scratch addObject:texture];
        }
        copyFromStaging(encoder, job, source);
        [encoder setArgumentTable:table];
        for (NSUInteger level = 0; level < target.mipmapLevelCount; ++level) {
            id<MTLTexture> from = level == 0 ? source : levelView(average, level - 1);
            id<MTLTexture> to = levelView(average, level), result = levelView(packed, level);
            [scratch addObjectsFromArray:@[from, to, result]];
            [encoder barrierAfterEncoderStages:MTLStageBlit | MTLStageDispatch beforeEncoderStages:MTLStageDispatch visibilityOptions:MTL4VisibilityOptionDevice];
            [encoder setComputePipelineState:level == 0 ? pipelines.importNormals : pipelines.reduceNormals];
            [table setTexture:from.gpuResourceID atIndex:0];
            [table setTexture:to.gpuResourceID atIndex:1];
            [table setTexture:result.gpuResourceID atIndex:2];
            [encoder dispatchThreads:MTLSizeMake(to.width, to.height, 1) threadsPerThreadgroup:MTLSizeMake(8, 8, 1)];
        }
        [encoder barrierAfterEncoderStages:MTLStageDispatch beforeEncoderStages:MTLStageBlit visibilityOptions:MTL4VisibilityOptionDevice];
        [encoder copyFromTexture:packed toTexture:target];
    }

    void encode(id<MTL4ComputeCommandEncoder> encoder, id<MTL4ArgumentTable> table, const Job& job, id<MTLTexture> target) {
        if (job.normalMap && !job.packed) return encodeNormalMap(encoder, table, job, target);
        copyFromStaging(encoder, job, target);
        if (job.levels == job.staged.levels) return;
        [encoder barrierAfterEncoderStages:MTLStageBlit beforeEncoderStages:MTLStageBlit visibilityOptions:MTL4VisibilityOptionDevice];
        [encoder generateMipmapsForTexture:target];
    }
};

bool fillStaging(const MapFile& map, std::span<const Job> jobs, uint8_t* staging, std::string& error) {
    std::vector<Piece> pieces;
    for (const Job& job : jobs) {
        for (size_t i = 0; i < (job.packed ? job.packed->chunks.size() : 1); ++i) pieces.push_back({&job, i});
    }
    const Piece* const from = pieces.data();
    std::mutex mutex;
    std::string failure;
    auto* const guard = &mutex;
    auto* const report = &failure;
    dispatch_apply(pieces.size(), DISPATCH_APPLY_AUTO, ^(size_t i) {
        std::string problem;
        if (!readPiece(map, from[i], staging + from[i].job->stagingOffset, problem)) {
            std::lock_guard lock(*guard);
            *report = problem;
        }
    });
    if (!failure.empty()) error = failure;
    return failure.empty();
}

// Gives each job its place in a staging buffer. Returns how many of them fit into one batch.
size_t planBatch(std::span<Job> jobs, size_t& bytes) {
    size_t count = 0;
    bytes = 0;
    for (Job& job : jobs) {
        const size_t size = (job.staged.bytes() + 255) & ~size_t(255);
        if (count > 0 && bytes + size > kStagingLimit) break;
        job.stagingOffset = bytes;
        bytes += size;
        ++count;
    }
    return count;
}

// `exact` keeps 8-bit textures free of the GPU's own lossy compression. Results are parallel to `jobs`.
bool runJobs(Gpu& gpu, const TexturePipelines& pipelines, const MapFile& map, std::vector<Job>& jobs, bool exact,
             std::vector<id<MTLTexture>>& results, std::string& error) {
    id<MTLBuffer> staging = nil;
    for (size_t first = 0; first < jobs.size();) {
        @autoreleasepool {
            size_t bytes = 0;
            const std::span<Job> batch = std::span(jobs).subspan(first, planBatch(std::span(jobs).subspan(first), bytes));
            if (staging.length < bytes) staging = gpu.newBuffer(bytes, @"texture staging");
            if (!fillStaging(map, batch, static_cast<uint8_t*>(staging.contents), error)) return false;

            Upload upload{gpu, pipelines, staging, gpu.newResidencySet(@"texture upload")};
            [upload.residency addAllocation:staging];
            const bool done = gpu.run(@"textures", upload.residency, error, [&](id<MTL4CommandBuffer> commands, ConstantArena&) {
                id<MTL4ComputeCommandEncoder> encoder = [commands computeCommandEncoder];
                id<MTL4ArgumentTable> table = gpu.newArgumentTable();
                [upload.scratch addObject:table];
                for (const Job& job : batch) {
                    const bmap::Texture& info = map.textures[job.index];
                    const MTLPixelFormat format = pixelFormat(info, job.normalMap, job.staged.blockSize);
                    const bool lossy = !exact && (format == MTLPixelFormatRGBA8Unorm || format == MTLPixelFormatRGBA8Unorm_sRGB);
                    id<MTLTexture> target = newTexture(gpu, format, info.width, info.height, info.layers, job.levels, MTLTextureUsageShaderRead, lossy, @(info.file));
                    [upload.residency addAllocation:target];
                    results.push_back(target);
                    upload.encode(encoder, table, job, target);
                }
                [upload.residency commit];
                [encoder endEncoding];
            });
            if (!done) return false;
            first += batch.size();
        }
    }
    return true;
}

Job newJob(const MapFile& map, uint32_t index, bool normalMap, bool mipmapped) {
    if (const std::optional<PackedTexture>& packed = map.packed[index]) return {index, normalMap, &*packed, packed->layout, packed->layout.levels, 0};
    const bmap::Texture& info = map.textures[index];
    const uint32_t levels = mipmapped ? uint32_t(std::bit_width(std::max(info.width, info.height))) : 1;
    return {index, normalMap, nullptr, {info.width, info.height, info.layers, 1, 1}, levels, 0};
}

}  // namespace

uint32_t packSharedExponent(simd_float3 color) {
    color = simd_clamp(color, 0.0f, 65408.0f);
    const float largest = simd_reduce_max(color);
    if (!(largest > 0)) return 0;
    const int exponent = std::max(-16, std::ilogb(largest)) + 1;
    float scale = std::ldexp(1.0f, 9 - exponent);
    int biased = exponent + 15;
    if (std::lround(largest * scale) == 512) {
        scale *= 0.5f;
        ++biased;
    }
    const simd_uint3 mantissa = simd_uint(color * scale + 0.5f);
    return mantissa.x | mantissa.y << 9 | mantissa.z << 18 | uint32_t(biased) << 27;
}

bool loadTextures(Gpu& gpu, const TexturePipelines& pipelines, const MapFile& map, MapTextures& out, std::string& error) {
    std::vector<Job> jobs;
    std::vector<id<MTLTexture> __strong*> places;
    const auto add = [&](uint32_t index, bool normalMap, bool mipmapped, id<MTLTexture> __strong& place) {
        if (std::find(places.begin(), places.end(), &place) != places.end()) return;
        jobs.push_back(newJob(map, index, normalMap, mipmapped));
        places.push_back(&place);
    };
    out.colors.resize(map.textures.size());
    out.normals.resize(map.textures.size());
    add(map.environment.skyTexture, false, true, out.sky);
    if (map.environment.lightmapTexture != bmap::kNoTexture) add(map.environment.lightmapTexture, false, false, out.lightmap);
    for (const bmap::Material& material : map.materials) {
        for (const uint32_t index : {material.baseColorTexture, material.ormTexture, material.emissiveTexture}) {
            if (index != bmap::kNoTexture) add(index, false, true, out.colors[index]);
        }
        if (material.normalTexture != bmap::kNoTexture) add(material.normalTexture, true, true, out.normals[material.normalTexture]);
    }
    std::vector<id<MTLTexture>> results;
    if (!runJobs(gpu, pipelines, map, jobs, false, results, error)) return false;
    for (size_t i = 0; i < results.size(); ++i) *places[i] = results[i];
    return true;
}

std::vector<uint8_t> buildMips(Gpu& gpu, const TexturePipelines& pipelines, const MapFile& map, uint32_t index, bool normalMap, std::string& error) {
    std::vector<Job> jobs{newJob(map, index, normalMap, true)};
    std::vector<id<MTLTexture>> results;
    if (!runJobs(gpu, pipelines, map, jobs, true, results, error)) return {};

    TextureLayout layout = jobs[0].staged;
    layout.levels = jobs[0].levels;
    id<MTLBuffer> texels = gpu.newBuffer(layout.bytes(), @"texture readback");
    id<MTLResidencySet> residency = gpu.newResidencySet(@"texture readback");
    [residency addAllocation:texels];
    [residency addAllocation:results[0]];
    const bool done = gpu.run(@"texture readback", residency, error, [&](id<MTL4CommandBuffer> commands, ConstantArena&) {
        id<MTL4ComputeCommandEncoder> encoder = [commands computeCommandEncoder];
        waitForEarlierWork(encoder, MTLStageBlit);
        size_t offset = 0;
        for (uint32_t i = 0; i < layout.levels; ++i) {
            const TextureLayout::Level level = layout.level(i);
            [encoder copyFromTexture:results[0] sourceSlice:0 sourceLevel:i sourceOrigin:MTLOriginMake(0, 0, 0)
                          sourceSize:MTLSizeMake(level.width, level.height, 1) toBuffer:texels destinationOffset:offset
              destinationBytesPerRow:level.rowBytes destinationBytesPerImage:level.layerBytes];
            offset += level.layerBytes;
        }
        [encoder endEncoding];
    });
    if (!done) return {};
    const auto* const bytes = static_cast<const uint8_t*>(texels.contents);
    return {bytes, bytes + layout.bytes()};
}

}  // namespace bhop
