#include "map_scene.h"

#include <cmath>

#include "shadow_pages.h"

namespace bhop {
namespace {

using namespace gpu;

constexpr uint32_t kShadowPageBudget = 640;  // about 450 MB
constexpr uint32_t kShadowPagesPerSubmission = 32;
constexpr float kCaptureNear = 2;
constexpr size_t kSharpProbes = 40;  // more than this many get cubes of half the size, to save memory

simd_float3 toSimd(Vec3 v) { return {v.x, v.y, v.z}; }
simd_float3 toSimd(const float (&v)[3]) { return {v[0], v[1], v[2]}; }

simd_float2 octahedral(Vec3 n) {
    n = n * (1 / (std::abs(n.x) + std::abs(n.y) + std::abs(n.z)));
    if (n.z >= 0) return {n.x, n.y};
    return {(1 - std::abs(n.y)) * (n.x >= 0 ? 1.0f : -1.0f), (1 - std::abs(n.x)) * (n.y >= 0 ? 1.0f : -1.0f)};
}
uint32_t packNormal(Vec3 n) {
    const simd_float2 e = octahedral(n);
    return uint32_t(uint16_t(std::lround(e.x * 32767))) | uint32_t(uint16_t(std::lround(e.y * 32767))) << 16;
}
uint32_t packTangent(const float (&t)[4]) {
    Vec3 direction{t[0], t[1], t[2]};
    if (!(dot(direction, direction) > 1e-12f)) direction = {1, 0, 0};
    const simd_float2 e = octahedral(normalize(direction));
    return uint32_t(uint16_t(std::lround(e.x * 32767))) | uint32_t(std::lround((e.y + 1) * 16383.5f)) << 16 | (t[3] < 0 ? 1u << 31 : 0);
}

uint32_t packLayeredTangent(const float (&t)[4]) {
    Vec3 direction{t[0], t[1], t[2]};
    if (!(dot(direction, direction) > 1e-12f)) direction = {1, 0, 0};
    const simd_float2 e = octahedral(normalize(direction));
    const float share = std::clamp(std::abs(t[3]) - 1, 0.0f, 1.0f);
    return uint32_t(std::lround((e.x + 1) * 2047.5f)) | uint32_t(std::lround((e.y + 1) * 1023.5f)) << 12 |
           uint32_t(std::lround(share * 255)) << 23 | (t[3] < 0 ? 1u << 31 : 0);
}

// How far the smooth surface that the normals describe lies from the triangles, at each vertex. Where it is
// hollow this is also about how far the neighbours of a triangle rise above its plane close by.
std::vector<float> bulges(const MapFile& map) {
    // Normals that differ more than this describe a crease drawn smooth, not a curve.
    constexpr float kCreaseCosine = 0.85f, kHighestAtCrease = 2;
    std::vector<float> result(map.vertices.size(), 0);
    for (size_t i = 0; i + 2 < map.indices.size(); i += 3) {
        const uint32_t corner[3] = {map.indices[i], map.indices[i + 1], map.indices[i + 2]};
        float highest = 0;
        for (int k = 0; k < 3; ++k) {
            const bmap::Vertex &a = map.vertices[corner[k]], &b = map.vertices[corner[(k + 1) % 3]];
            // An arc over a chord, from the angle between the normals at its ends.
            const float arc = std::abs(dot(b.normal - a.normal, b.position - a.position)) / 8;
            highest = std::max(highest, dot(a.normal, b.normal) > kCreaseCosine ? arc : std::min(arc, kHighestAtCrease));
        }
        if (highest < 1e-3f) continue;
        for (uint32_t v : corner) result[v] = std::max(result[v], highest);
    }
    return result;
}

MTLTextureDescriptor* cubeDescriptor(MTLPixelFormat format, uint32_t size, uint32_t cubes, NSUInteger mips, MTLTextureUsage usage) {
    MTLTextureDescriptor* descriptor = [MTLTextureDescriptor textureCubeDescriptorWithPixelFormat:format size:size mipmapped:YES];
    if (cubes > 0) {
        descriptor.textureType = MTLTextureTypeCubeArray;
        descriptor.arrayLength = cubes;
    }
    descriptor.mipmapLevelCount = mips;
    descriptor.storageMode = MTLStorageModePrivate;
    descriptor.usage = usage;
    return descriptor;
}

}  // namespace

Frustum Frustum::of(const gpu::Frame& frame) {
    const auto side = [&](simd_float3 edge, float sign) {
        // Contains the eye, the edge ray and the axis perpendicular to `edge`.
        const simd_float3 n = simd_normalize(simd_normalize(edge) * sign - frame.forward * simd_length(edge));
        return Plane{{n.x, n.y, n.z}, 0};
    };
    return {.sides = {side(frame.right, 1), side(frame.right, -1), side(frame.up, 1), side(frame.up, -1)}};
}

bool Frustum::sees(const Aabb& box, simd_float3 eye) const {
    if (box.max.z <= floor) return false;
    const Vec3 e{eye.x, eye.y, eye.z};
    for (const Plane& side : sides) {
        const Vec3 nearest{side.n.x > 0 ? box.min.x : box.max.x, side.n.y > 0 ? box.min.y : box.max.y, side.n.z > 0 ? box.min.z : box.max.z};
        if (dot(side.n, nearest - e) > 0) return false;
    }
    return true;
}

DrawCounts MapScene::drawVisible(id<MTL4RenderCommandEncoder> encoder, std::span<const DrawItem> items, const Frustum& frustum, simd_float3 eye,
                                 const uint32_t* seen) const {
    DrawCounts counts;
    for (const DrawItem& item : items) {
        if (seen && !(seen[item.id / 32] >> (item.id % 32) & 1)) continue;
        if (!frustum.sees(item.bounds, eye)) continue;
        [encoder drawIndexedPrimitives:MTLPrimitiveTypeTriangle indexCount:item.indexCount indexType:MTLIndexTypeUInt32 indexBuffer:item.indices
                     indexBufferLength:item.indexCount * sizeof(uint32_t) instanceCount:1 baseVertex:0 baseInstance:item.id];
        ++counts.draws;
        counts.triangles += item.indexCount / 3;
    }
    return counts;
}

const uint32_t* MapScene::seenFrom(simd_float3 eye) const {
    if (nodes_.empty()) return nullptr;
    int32_t at = 0;
    while (at >= 0) {
        const Plane& plane = nodes_[size_t(at)].plane;
        at = nodes_[size_t(at)].child[dot(plane.n, Vec3{eye.x, eye.y, eye.z}) >= plane.d ? 0 : 1];
    }
    return at == -1 ? nullptr : seen_.data() + size_t(-2 - at) * seenWords_;
}

bool MapScene::seesWater(const Frustum& frustum, simd_float3 eye) const {
    const uint32_t* const seen = seenFrom(eye);
    return std::any_of(water.begin(), water.end(), [&](const DrawItem& item) {
        return (!seen || (seen[item.id / 32] >> (item.id % 32) & 1)) && frustum.sees(item.bounds, eye);
    });
}

// Builds a MapScene step by step. Every step returns false and sets `error` when it fails.
struct MapScene::Loader {
    Gpu& gpu;
    const SharedAssets& assets;
    std::string& error;
    MapFile map;
    MapScene& out;

    LightSpace light{};
    MapTextures textures{};
    Scene constants{};
    std::vector<Probe> probes;
    id<MTLBuffer> vertexBuffer = nil, indexBuffer = nil, materialBuffer = nil, drawBuffer = nil, probeBuffer = nil, pageBuffer = nil;

    template <typename T>
    id<MTLBuffer> upload(const std::vector<T>& values, NSString* label) {
        id<MTLBuffer> buffer = gpu.newBuffer(values.size() * sizeof(T), label);
        std::memcpy(buffer.contents, values.data(), values.size() * sizeof(T));
        return keep(buffer);
    }
    template <typename T>
    T keep(T allocation) {
        [out.residency addAllocation:allocation];
        return allocation;
    }
    Scene& scene() { return *static_cast<Scene*>(out.scene.contents); }

    void geometry() {
        std::vector<gpu::Vertex> vertices(map.vertices.size());
        const std::vector<float> bulge = bulges(map);
        for (size_t i = 0; i < vertices.size(); ++i) {
            const bmap::Vertex& v = map.vertices[i];
            vertices[i] = {{v.position.x, v.position.y, v.position.z}, packNormal(v.normal), packTangent(v.tangent),
                           {v.uv[0], v.uv[1]}, {v.lightmapUv[0], v.lightmapUv[1]}, bulge[i]};
        }
        for (const bmap::Draw& draw : map.draws) {
            if (!(map.materials[draw.material].flags & bmap::kMaterialTwoLayers)) continue;
            for (uint32_t i : map.indices.subspan(draw.firstIndex, draw.indexCount)) vertices[i].tangent = packLayeredTangent(map.vertices[i].tangent);
        }
        vertexBuffer = upload(vertices, @"vertices");
        indexBuffer = upload(std::vector<uint32_t>(map.indices.begin(), map.indices.end()), @"indices");
        scene().vertices = vertexBuffer.gpuAddress;
    }

    void materials() {
        const auto texture = [&](const std::vector<id<MTLTexture>>& role, uint32_t index) {
            return (index == bmap::kNoTexture ? assets.white : role[index]).gpuResourceID;
        };
        std::vector<Material> materials;
        for (const bmap::Material& m : map.materials) {
            Material material{};
            material.baseColor = {m.baseColor[0], m.baseColor[1], m.baseColor[2], m.baseColor[3]};
            material.emissive = toSimd(m.emissive);
            material.roughness = m.roughness;
            material.metallic = m.metallic;
            material.normalScale = m.normalScale;
            const bool vertexLight = m.flags & bmap::kMaterialVertexLight, twoLayers = m.flags & bmap::kMaterialTwoLayers;
            const bool black = m.baseColor[0] == 0 && m.baseColor[1] == 0 && m.baseColor[2] == 0;
            const bool onlyGlows = black && m.metallic >= 1 && m.ormTexture == bmap::kNoTexture;
            material.bits = (m.normalTexture != bmap::kNoTexture && !vertexLight ? kMaterialHasNormalMap : 0) |
                            (m.emissiveTexture != bmap::kNoTexture && !twoLayers ? kMaterialHasEmissiveMap : 0) |
                            (hasBc5Normals(map, m) ? kMaterialDeviationInOrm : 0) |
                            (m.flags & bmap::kMaterialPaint ? kMaterialPaint : 0) |
                            (vertexLight ? kMaterialVertexLight : 0) | (twoLayers ? kMaterialTwoLayers : 0) | (onlyGlows ? kMaterialOnlyGlows : 0);
            material.baseColorMap = texture(textures.colors, m.baseColorTexture);
            material.normalMap = texture(textures.normals, m.normalTexture);
            material.ormMap = texture(textures.colors, m.ormTexture);
            material.emissiveMap = texture(textures.colors, m.emissiveTexture);
            materials.push_back(material);
        }
        for (const auto& role : {textures.colors, textures.normals}) {
            for (id<MTLTexture> t : role) if (t) keep(t);
        }
        keep(textures.sky);
        if (textures.lightmap) keep(textures.lightmap);
        materialBuffer = upload(materials, @"materials");
        scene().materials = materialBuffer.gpuAddress;
        scene().sky = textures.sky.gpuResourceID;
        scene().hasLightmap = textures.lightmap != nil;
        if (textures.lightmap) scene().lightmap = textures.lightmap.gpuResourceID;
    }

    void environment() {
        const bmap::Environment& e = map.environment;
        const Vec3 sun = normalize(e.sunDirection);
        light = LightSpace::facing(dot(sun, sun) > 0 ? sun : Vec3{0, 0, 1});
        Scene& s = scene();
        s.sunDirection = toSimd(light.sun);
        s.lightRight = toSimd(light.right);
        s.lightUp = toSimd(light.up);
        s.sunRadiance = toSimd(e.sunRadiance);
        s.sunAngularRadius = std::max(e.sunAngularRadius, 1e-4f);
        s.fogColor = toSimd(e.fogColor);
        s.fogDensity = e.fogDensity;
        s.fogHeight = e.fogHeight;
        s.fogFalloff = e.fogFalloff;
        s.waterHeight = e.waterHeight;
        s.environmentBrdf = assets.environmentBrdf.gpuResourceID;
        s.waves = assets.waves.gpuResourceID;
        out.exposure = e.exposure;
        out.steadiness = e.steadiness;
        out.waterHeight = e.waterHeight;
        for (const bmap::Material& m : map.materials) {
            if (!(m.flags & bmap::kMaterialWater)) continue;
            // Base colour is what deep water scatters back. Channels it lacks are absorbed first.
            const simd_float3 color = {m.baseColor[0], m.baseColor[1], m.baseColor[2]};
            const float strongest = std::max(simd_reduce_max(color), 1e-4f);
            s.hasWater = m.flags & bmap::kMaterialPool ? kWaterPool : kWaterSea;
            s.waterColor = color;
            s.waveScale = m.normalScale;
            s.waterExtinction = (1.2f - color / strongest) * 0.02f * m.baseColor[3];
            break;
        }
    }

    // Candidates for each draw, smallest box first.
    void drawList() {
        std::vector<uint32_t> bySize(map.probes.size());
        for (uint32_t i = 0; i < bySize.size(); ++i) bySize[i] = i;
        const auto volume = [&](uint32_t i) {
            const Vec3 size = map.probes[i].influence.max - map.probes[i].influence.min;
            return size.x * size.y * size.z;
        };
        std::sort(bySize.begin(), bySize.end(), [&](uint32_t a, uint32_t b) { return volume(a) < volume(b); });

        std::vector<DrawInfo> infos;
        for (const bmap::Draw& draw : map.draws) {
            DrawInfo info{};
            info.material = draw.material;
            uint32_t count = 0;
            for (uint32_t p : bySize) {
                const Probe& probe = probes[p + 1];
                const Vec3 low{probe.boxMin.x - probe.fade, probe.boxMin.y - probe.fade, probe.boxMin.z - probe.fade};
                const Vec3 high{probe.boxMax.x + probe.fade, probe.boxMax.y + probe.fade, probe.boxMax.z + probe.fade};
                const bool touches = low.x < draw.bounds.max.x && high.x > draw.bounds.min.x && low.y < draw.bounds.max.y &&
                                     high.y > draw.bounds.min.y && low.z < draw.bounds.max.z && high.z > draw.bounds.min.z;
                if (!touches || count == kProbesPerDraw) continue;
                info.probes[count++] = uint8_t(p + 1);
                const bool contains = probe.boxMin.x <= draw.bounds.min.x && probe.boxMax.x >= draw.bounds.max.x &&
                                      probe.boxMin.y <= draw.bounds.min.y && probe.boxMax.y >= draw.bounds.max.y &&
                                      probe.boxMin.z <= draw.bounds.min.z && probe.boxMax.z >= draw.bounds.max.z;
                if (contains) break;  // nothing is left for larger ones to add
            }
            if (count < kProbesPerDraw) info.probes[count] = uint8_t(kProbeNone);

            const uint32_t flags = map.materials[draw.material].flags;
            std::vector<DrawItem>& list = flags & bmap::kMaterialWater ? out.water : flags & (bmap::kMaterialGlass | bmap::kMaterialPaint) ? out.glass
                                          : flags & bmap::kMaterialCutout ? out.cutout
                                          : flags & bmap::kMaterialShadowOnly ? out.shadowOnly
                                          : flags & bmap::kMaterialTwoSided ? out.twoSided : out.opaque;
            if (draw.indexCount > 0) {
                list.push_back({draw.bounds, indexBuffer.gpuAddress + draw.firstIndex * sizeof(uint32_t), draw.indexCount, uint32_t(infos.size())});
            }
            infos.push_back(info);
        }
        drawBuffer = upload(infos, @"draws");
        scene().draws = drawBuffer.gpuAddress;
    }

    void probeList() {
        probes.assign(map.probes.size() + 1, Probe{});
        for (size_t i = 0; i < map.probes.size(); ++i) {
            const bmap::Probe& source = map.probes[i];
            const Vec3 size = source.influence.max - source.influence.min;
            Probe& probe = probes[i + 1];
            probe.position = toSimd(source.position);
            probe.boxMin = toSimd(source.influence.min);
            probe.boxMax = toSimd(source.influence.max);
            probe.fade = std::clamp(0.25f * std::min({size.x, size.y, size.z}), 1.0f, 128.0f);
        }
        probeBuffer = upload(probes, @"probes");
        scene().probes = probeBuffer.gpuAddress;
    }

    // ---- Sun shadow ----

    // One slice per page.
    id<MTLTexture> newPageTexture(MTLPixelFormat format, uint32_t size, uint32_t pages, uint32_t levels, MTLTextureUsage usage, NSString* label) {
        MTLTextureDescriptor* info = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:format width:size height:size mipmapped:levels > 1];
        info.textureType = MTLTextureType2DArray;
        info.arrayLength = pages;
        info.mipmapLevelCount = levels;
        info.storageMode = MTLStorageModePrivate;
        info.usage = usage | MTLTextureUsageShaderRead;
        id<MTLTexture> texture = [gpu.device newTextureWithDescriptor:info];
        texture.label = label;
        return texture;
    }

    void rasterizePage(id<MTL4CommandBuffer> commands, ConstantArena& arena, id<MTL4ArgumentTable> table, id<MTLTexture> depth, id<MTLTexture> planes,
                       const ShadowPage& page, uint32_t layer, std::span<const std::pair<Aabb, const DrawItem*>> casters) {
        const float extent = page.texel * kShadowPageSize;
        const simd_float3 r = toSimd(light.right), u = toSimd(light.up), s = toSimd(light.sun);
        const float sx = 2 / extent, sy = -2 / extent, sz = -1 / page.depthRange;
        const ShadowRasterUniforms uniforms = {simd_matrix(
            simd_make_float4(r.x * sx, u.x * sy, s.x * sz, 0), simd_make_float4(r.y * sx, u.y * sy, s.y * sz, 0),
            simd_make_float4(r.z * sx, u.z * sy, s.z * sz, 0),
            simd_make_float4(-1 - page.origin.x * sx, 1 - page.origin.y * sy, -page.depthMin / page.depthRange, 1)), simd_float2(page.depthRange / page.texel)};
        [table setAddress:arena.push(uniforms) atIndex:kSlotPass];
        for (NSUInteger mip = 0; mip < kShadowMipCount; ++mip) {
            MTL4RenderPassDescriptor* pass = [MTL4RenderPassDescriptor new];
            pass.depthAttachment.texture = depth;
            pass.depthAttachment.slice = layer;
            pass.depthAttachment.level = mip;
            pass.depthAttachment.loadAction = MTLLoadActionClear;
            pass.depthAttachment.clearDepth = 1;
            pass.depthAttachment.storeAction = MTLStoreActionStore;
            if (mip == 0) {
                pass.colorAttachments[0].texture = planes;
                pass.colorAttachments[0].slice = layer % kShadowPagesPerSubmission;
                pass.colorAttachments[0].loadAction = MTLLoadActionDontCare;
                pass.colorAttachments[0].storeAction = MTLStoreActionStore;
            }
            id<MTL4RenderCommandEncoder> encoder = [commands renderCommandEncoderWithDescriptor:pass];
            [encoder setRenderPipelineState:mip == 0 ? assets.shadowPlanes : assets.shadowRaster];
            [encoder setDepthStencilState:assets.shadowDepth];
            [encoder setDepthClipMode:MTLDepthClipModeClamp];
            [encoder setArgumentTable:table atStages:MTLRenderStageVertex | MTLRenderStageFragment];
            for (const auto& [bounds, item] : casters) {
                if (bounds.max.x < page.origin.x || bounds.min.x > page.origin.x + extent || bounds.max.y < page.origin.y ||
                    bounds.min.y > page.origin.y + extent || bounds.min.z > page.depthMin + page.depthRange) continue;
                [encoder drawIndexedPrimitives:MTLPrimitiveTypeTriangle indexCount:item->indexCount indexType:MTLIndexTypeUInt32
                                   indexBuffer:item->indices indexBufferLength:item->indexCount * sizeof(uint32_t)];
            }
            [encoder endEncoding];
        }
    }

    bool shadows() {
        const float* sun = map.environment.sunRadiance;
        const ShadowPlan plan = sun[0] + sun[1] + sun[2] > 0 ? planShadowPages(map, light, kShadowPageBudget) : ShadowPlan{.table = {uint16_t(kShadowNoPage)}};
        const uint32_t pageCount = std::max<uint32_t>(uint32_t(plan.pages.size()), 1);

        id<MTLTexture> depth = keep(newPageTexture(MTLPixelFormatDepth16Unorm, kShadowPageSize, pageCount, kShadowMipCount, MTLTextureUsageRenderTarget, @"shadow depth"));
        id<MTLTexture> cells = keep(newPageTexture(MTLPixelFormatRGBA16Unorm, kShadowCellsPerPage, pageCount, 1, MTLTextureUsageShaderWrite, @"shadow cells"));
        id<MTLTexture> gaps = keep(newPageTexture(MTLPixelFormatR8Uint, kShadowPageSize / 2, pageCount, 1, MTLTextureUsageShaderWrite, @"shadow gaps"));
        // Needed only while the pages of one submission are made.
        id<MTLTexture> planes = keep(newPageTexture(kShadowPlaneFormat, kShadowPageSize, kShadowPagesPerSubmission, 1, MTLTextureUsageRenderTarget, @"shadow planes"));
        id<MTLTexture> blocks = keep(newPageTexture(MTLPixelFormatRG16Unorm, kShadowPageSize / kShadowBlockSize, kShadowPagesPerSubmission, 1, MTLTextureUsageShaderWrite, @"shadow blocks"));

        MTLTextureDescriptor* tableInfo = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatR16Uint
                                                                                             width:plan.columns height:plan.rows mipmapped:NO];
        tableInfo.storageMode = MTLStorageModeShared;
        tableInfo.usage = MTLTextureUsageShaderRead;
        id<MTLTexture> table = keep([gpu.device newTextureWithDescriptor:tableInfo]);
        table.label = @"shadow table";
        [table replaceRegion:MTLRegionMake2D(0, 0, plan.columns, plan.rows) mipmapLevel:0 withBytes:plan.table.data() bytesPerRow:plan.columns * 2];

        pageBuffer = upload(plan.pages.empty() ? std::vector<ShadowPage>(1) : plan.pages, @"shadow pages");
        Scene& s = scene();
        s.shadowPages = pageBuffer.gpuAddress;
        s.shadowCells = cells.gpuResourceID;
        s.shadowGaps = gaps.gpuResourceID;
        s.shadowTable = table.gpuResourceID;
        s.shadowTableOrigin = plan.origin;
        s.shadowTableCell = plan.cell;
        NSMutableArray<id<MTLTexture>>* mips = [NSMutableArray array];
        for (NSUInteger mip = 0; mip < kShadowMipCount; ++mip) {
            id<MTLTexture> view = [depth newTextureViewWithPixelFormat:depth.pixelFormat textureType:MTLTextureType2DArray
                                                                levels:NSMakeRange(mip, 1) slices:NSMakeRange(0, pageCount)];
            s.shadowDepth[mip] = view.gpuResourceID;
            [mips addObject:view];
        }

        [out.views addObjectsFromArray:mips];

        std::vector<std::pair<Aabb, const DrawItem*>> casters;
        for (const auto* list : {&out.opaque, &out.twoSided, &out.shadowOnly}) {
            for (const DrawItem& item : *list) casters.emplace_back(light.bounds(item.bounds), &item);
        }
        for (uint32_t first = 0; first < plan.pages.size(); first += kShadowPagesPerSubmission) {
            const uint32_t last = std::min(first + kShadowPagesPerSubmission, uint32_t(plan.pages.size()));
            const bool done = gpu.run(@"sun shadow", out.residency, error, [&](id<MTL4CommandBuffer> commands, ConstantArena& arena) {
                id<MTL4ArgumentTable> raster = gpu.newArgumentTable(), compute = gpu.newArgumentTable();
                [scratch addObjectsFromArray:@[raster, compute]];
                [raster setAddress:out.scene.gpuAddress atIndex:kSlotScene];
                for (uint32_t layer = first; layer < last; ++layer) rasterizePage(commands, arena, raster, depth, planes, plan.pages[layer], layer, casters);

                id<MTL4ComputeCommandEncoder> encoder = [commands computeCommandEncoder];
                waitForEarlierWork(encoder, MTLStageDispatch);
                [encoder setArgumentTable:compute];
                for (NSUInteger mip = 0; mip < mips.count; ++mip) [compute setTexture:mips[mip].gpuResourceID atIndex:mip];
                [compute setTexture:planes.gpuResourceID atIndex:4];
                [compute setTexture:blocks.gpuResourceID atIndex:5];
                [compute setTexture:gaps.gpuResourceID atIndex:6];
                [compute setTexture:cells.gpuResourceID atIndex:7];
                const auto forEachPage = [&](id<MTLComputePipelineState> pipeline, NSUInteger size) {
                    [encoder setComputePipelineState:pipeline];
                    for (uint32_t layer = first; layer < last; ++layer) {
                        const ShadowPage& page = plan.pages[layer];
                        const ShadowClassifyUniforms uniforms = {page.texel, page.depthRange, s.sunAngularRadius, layer, layer % kShadowPagesPerSubmission};
                        [compute setAddress:arena.push(uniforms) atIndex:kSlotPass];
                        [encoder dispatchThreads:MTLSizeMake(size, size, 1) threadsPerThreadgroup:MTLSizeMake(8, 8, 1)];
                    }
                };
                forEachPage(assets.summarizeShadowBlocks, kShadowPageSize / kShadowBlockSize);
                forEachPage(assets.measureShadowGaps, kShadowPageSize / 2);
                [encoder barrierAfterEncoderStages:MTLStageDispatch beforeEncoderStages:MTLStageDispatch visibilityOptions:MTL4VisibilityOptionDevice];
                forEachPage(assets.classifyShadowCells, kShadowCellsPerPage);
                [encoder endEncoding];
            });
            if (!done) return false;
        }
        [out.residency removeAllocation:planes];
        [out.residency removeAllocation:blocks];
        return true;
    }

    // ---- Reflections ----

    struct CubeTarget {
        id<MTLTexture> prefiltered;  // cube array, one entry per probe
        id<MTLTexture> capture;      // cube the scene is rendered to, with mips
    };

    CubeTarget newCubeTarget(uint32_t size) {
        const MTLTextureUsage usage = MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite;
        CubeTarget target;
        target.prefiltered = [gpu.device newTextureWithDescriptor:cubeDescriptor(MTLPixelFormatRGB9E5Float, size, uint32_t(probes.size()), kProbeMipCount, usage)];
        target.prefiltered.label = @"probe cubes";
        const NSUInteger fullChain = NSUInteger(std::log2(size)) + 1;
        target.capture = [gpu.device newTextureWithDescriptor:cubeDescriptor(MTLPixelFormatRGBA16Float, size, 0, fullChain, usage | MTLTextureUsageRenderTarget)];
        target.capture.label = @"probe capture";
        return target;
    }

    void prefilter(id<MTL4CommandBuffer> commands, ConstantArena& arena, const CubeTarget& target, uint32_t layer) {
        id<MTL4ComputeCommandEncoder> encoder = [commands computeCommandEncoder];
        id<MTL4ArgumentTable> table = gpu.newArgumentTable();
        [scratch addObject:table];
        waitForEarlierWork(encoder, MTLStageBlit | MTLStageDispatch);
        [encoder generateMipmapsForTexture:target.capture];
        [encoder barrierAfterEncoderStages:MTLStageBlit beforeEncoderStages:MTLStageDispatch visibilityOptions:MTL4VisibilityOptionDevice];
        [encoder setArgumentTable:table];
        [table setTexture:target.capture.gpuResourceID atIndex:0];
        [encoder setComputePipelineState:assets.prefilterCube];
        const uint32_t size = uint32_t(target.capture.width);
        for (int mip = 0; mip < kProbeMipCount; ++mip) {
            id<MTLTexture> level = [target.prefiltered newTextureViewWithPixelFormat:target.prefiltered.pixelFormat textureType:MTLTextureTypeCubeArray
                                                                              levels:NSMakeRange(NSUInteger(mip), 1)
                                                                              slices:NSMakeRange(0, target.prefiltered.arrayLength * 6)];
            [scratch addObject:level];
            const CubeUniforms uniforms = {float(mip) / (kProbeMipCount - 1), mip == 0 ? 1u : 256u, size, layer};
            [table setTexture:level.gpuResourceID atIndex:1];
            [table setAddress:arena.push(uniforms) atIndex:kSlotPass];
            [encoder dispatchThreads:MTLSizeMake(level.width, level.height, 6) threadsPerThreadgroup:MTLSizeMake(8, 8, 1)];
        }
        [encoder setComputePipelineState:assets.projectIrradiance];
        [table setAddress:probeBuffer.gpuAddress atIndex:kSlotPass];
        [table setAddress:arena.push(CubeUniforms{0, 0, size, layer}) atIndex:kSlotExtra];
        [encoder dispatchThreads:MTLSizeMake(1, 1, 1) threadsPerThreadgroup:MTLSizeMake(1, 1, 1)];
        [encoder endEncoding];
    }

    void renderFace(id<MTL4CommandBuffer> commands, ConstantArena& arena, id<MTL4ArgumentTable> table, id<MTLTexture> color, id<MTLTexture> depth,
                    id<MTLTexture> target, uint32_t face, simd_float3 eye) {
        static const simd_float3 forward[6] = {{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}};
        static const simd_float3 right[6] = {{0, 0, -1}, {0, 0, 1}, {1, 0, 0}, {1, 0, 0}, {1, 0, 0}, {-1, 0, 0}};
        static const simd_float3 up[6] = {{0, 1, 0}, {0, 1, 0}, {0, 0, -1}, {0, 0, 1}, {0, 1, 0}, {0, 1, 0}};
        gpu::Frame frame{};
        frame.eye = eye;
        frame.forward = forward[face];
        frame.right = right[face];
        frame.up = up[face];
        frame.targetSize = {float(target.width), float(target.width)};
        frame.pixelAngle = 2.0f / float(target.width);
        frame.exposure = 1;
        frame.clipFromRelative = simd_transpose(simd_matrix(
            simd_make_float4(frame.right, 0), simd_make_float4(frame.up, 0), simd_make_float4(0, 0, 0, kCaptureNear), simd_make_float4(frame.forward, 0)));

        MTL4RenderPassDescriptor* pass = [MTL4RenderPassDescriptor new];
        pass.colorAttachments[0].texture = color;
        pass.colorAttachments[0].resolveTexture = target;
        pass.colorAttachments[0].resolveSlice = face;
        pass.colorAttachments[0].loadAction = MTLLoadActionDontCare;
        pass.colorAttachments[0].storeAction = MTLStoreActionMultisampleResolve;
        pass.depthAttachment.texture = depth;
        pass.depthAttachment.loadAction = MTLLoadActionClear;
        pass.depthAttachment.clearDepth = 0;
        pass.depthAttachment.storeAction = MTLStoreActionDontCare;
        id<MTL4RenderCommandEncoder> encoder = [commands renderCommandEncoderWithDescriptor:pass];
        waitForEarlierWork(encoder, MTLStageFragment);
        [table setAddress:arena.push(frame) atIndex:kSlotFrame];
        [encoder setArgumentTable:table atStages:MTLRenderStageVertex | MTLRenderStageFragment];
        [encoder setFrontFacingWinding:MTLWindingClockwise];  // cube faces are mirrored
        [encoder setDepthStencilState:assets.depthWrite];
        [encoder setRenderPipelineState:assets.captureOpaque];
        const Frustum frustum = Frustum::of(frame);
        const uint32_t* const seen = out.seenFrom(eye);
        [encoder setCullMode:MTLCullModeBack];
        out.drawVisible(encoder, out.opaque, frustum, eye, seen);
        [encoder setCullMode:MTLCullModeNone];
        out.drawVisible(encoder, out.twoSided, frustum, eye, seen);
        if (!out.cutout.empty()) {
            [encoder setRenderPipelineState:assets.captureCutout];
            out.drawVisible(encoder, out.cutout, frustum, eye, seen);
        }
        [encoder setDepthStencilState:assets.depthTest];
        [encoder setRenderPipelineState:assets.captureSky];
        [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
        [encoder endEncoding];
    }

    bool skyCube(const CubeTarget& target) {
        return gpu.run(@"sky cube", out.residency, error, [&](id<MTL4CommandBuffer> commands, ConstantArena& arena) {
            id<MTL4ComputeCommandEncoder> encoder = [commands computeCommandEncoder];
            id<MTL4ArgumentTable> table = gpu.newArgumentTable();
            [scratch addObject:table];
            [encoder setComputePipelineState:assets.skyToCube];
            [encoder setArgumentTable:table];
            [table setTexture:textures.sky.gpuResourceID atIndex:0];
            [table setTexture:target.capture.gpuResourceID atIndex:1];
            [encoder dispatchThreads:MTLSizeMake(target.capture.width, target.capture.width, 6) threadsPerThreadgroup:MTLSizeMake(8, 8, 1)];
            [encoder endEncoding];
            prefilter(commands, arena, target, 0);
        });
    }

    id<MTLTexture> multisampled(MTLPixelFormat format, uint32_t size) {
        MTLTextureDescriptor* descriptor = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:format width:size height:size mipmapped:NO];
        descriptor.textureType = MTLTextureType2DMultisample;
        descriptor.sampleCount = 4;
        descriptor.storageMode = MTLStorageModeMemoryless;
        descriptor.usage = MTLTextureUsageRenderTarget;
        return [gpu.device newTextureWithDescriptor:descriptor];
    }

    // Captures every probe at `size`. Surfaces seen by the captures reflect scene().probeCubes.
    bool captureProbes(const CubeTarget& target) {
        const uint32_t size = uint32_t(target.capture.width);
        id<MTLTexture> color = multisampled(MTLPixelFormatRGBA16Float, size), depth = multisampled(MTLPixelFormatDepth32Float, size);
        for (uint32_t layer = 1; layer < probes.size(); ++layer) {
            const bool done = gpu.run(@"reflection probe", out.residency, error, [&](id<MTL4CommandBuffer> commands, ConstantArena& arena) {
                id<MTL4ArgumentTable> table = gpu.newArgumentTable();
                [scratch addObject:table];
                [table setAddress:out.scene.gpuAddress atIndex:kSlotScene];
                for (uint32_t face = 0; face < 6; ++face) renderFace(commands, arena, table, color, depth, target.capture, face, probes[layer].position);
                prefilter(commands, arena, target, layer);
            });
            if (!done) return false;
        }
        return true;
    }

    // Two rounds, so that shiny things seen in reflections have reflections of their own. The first
    // round is small and only reflects the sky.
    bool reflections() {
        const CubeTarget first = newCubeTarget(128);
        const CubeTarget final = newCubeTarget(probes.size() <= kSharpProbes ? 512 : 256);
        for (const CubeTarget& target : {first, final}) {
            [out.residency addAllocation:target.prefiltered];
            [out.residency addAllocation:target.capture];
        }
        // Until the first round is done every probe answers with the sky.
        scene().probeCubes = first.prefiltered.gpuResourceID;
        auto* infos = static_cast<DrawInfo*>(drawBuffer.contents);
        const std::vector<DrawInfo> candidates(infos, infos + map.draws.size());
        for (size_t i = 0; i < map.draws.size(); ++i) infos[i].probes[0] = uint8_t(kProbeNone);
        if (!skyCube(first) || !captureProbes(first)) return false;
        std::copy(candidates.begin(), candidates.end(), infos);

        if (!skyCube(final) || !captureProbes(final)) return false;
        scene().probeCubes = final.prefiltered.gpuResourceID;
        [out.residency removeAllocation:first.prefiltered];
        [out.residency removeAllocation:first.capture];
        [out.residency removeAllocation:final.capture];
        return true;
    }

    NSMutableArray* scratch = [NSMutableArray array];  // kept alive until loading ends
};

std::unique_ptr<MapScene> MapScene::load(Gpu& gpu, const SharedAssets& assets, const std::string& path, std::string& error) {
    std::optional<MapFile> file = readMapFile(path, error);
    if (!file) return nullptr;
    auto result = std::make_unique<MapScene>();
    result->residency = gpu.newResidencySet(@"map");
    result->scene = gpu.newBuffer(sizeof(Scene), @"scene");
    std::memset(result->scene.contents, 0, sizeof(Scene));
    [result->residency addAllocation:result->scene];
    for (id<MTLTexture> texture in @[assets.environmentBrdf, assets.waves, assets.white]) [result->residency addAllocation:texture];

    Loader loader{.gpu = gpu, .assets = assets, .error = error, .map = std::move(*file), .out = *result};
    if (!loadTextures(gpu, assets.textures, loader.map, loader.textures, error)) return nullptr;
    result->nodes_.assign(loader.map.nodes.begin(), loader.map.nodes.end());
    result->seen_.assign(loader.map.seen.begin(), loader.map.seen.end());
    result->seenWords_ = (loader.map.draws.size() + 31) / 32;
    loader.environment();
    loader.geometry();
    loader.materials();
    loader.probeList();
    loader.drawList();
    if (!loader.shadows() || !loader.reflections()) return nullptr;
    [result->residency commit];
    return result;
}

}  // namespace bhop
