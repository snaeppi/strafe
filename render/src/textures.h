#pragma once
// Turns the texture files of a map into GPU textures.
#include "gpu.h"
#include "map_file.h"

namespace bhop {

struct MapTextures {
    // Parallel to MapFile::textures. nil where the map does not use the texture in that role.
    std::vector<id<MTLTexture>> colors;   // base colour, ORM, emissive
    std::vector<id<MTLTexture>> normals;  // xy = normal.xy, z = slope deviation lost to filtering, unless the file is packed
    id<MTLTexture> sky;
    id<MTLTexture> lightmap;  // nil if the map has none
};

struct TexturePipelines {
    id<MTLComputePipelineState> importNormals, reduceNormals;
};

bool loadTextures(Gpu& gpu, const TexturePipelines& pipelines, const MapFile& map, MapTextures& out, std::string& error);

// For the packer: an 8-bit texture with the mips that loadTextures would give it, large to small, four
// bytes per texel. Empty on failure.
std::vector<uint8_t> buildMips(Gpu& gpu, const TexturePipelines& pipelines, const MapFile& map, uint32_t index, bool normalMap, std::string& error);
uint32_t packSharedExponent(simd_float3 color);  // one texel of TextureFormat::Rgb9e5Float

}  // namespace bhop
