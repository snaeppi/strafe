#include "bhop/renderer.h"

#include <array>
#include <cmath>
#include <optional>

#include "adaptation.h"
#include "diagnostics.h"
#include "ghost_mesh.h"
#include "map_scene.h"

namespace bhop {
namespace {

using namespace gpu;

constexpr uint32_t kFramesInFlight = 3;
constexpr uint32_t kSamples = 4;
// The largest tile that fits 48 bytes per pixel of multisampled colour and depth.
constexpr NSUInteger kTileWidth = 32, kTileHeight = 16;
constexpr float kNearPlane = 1;
constexpr float kHighestHeadroom = 8;
constexpr float kBloomStrength = 0.05f;
constexpr uint32_t kBloomLevels = 7;
constexpr uint32_t kWaveTexels = 256;
constexpr MTLPixelFormat kSceneFormat = MTLPixelFormatRGBA16Float;
constexpr MTLPixelFormat kDepthFormat = MTLPixelFormatDepth32Float;

struct Pipelines {
    id<MTLRenderPipelineState> opaque, cutout, sky, mirrorOpaque, mirrorCutout, mirrorSky, water, glass, ghostDepth, ghost, resolve, post, placed, overlay;
    id<MTLComputePipelineState> waves, meter, bloomFirst, bloomDown, bloomUp;
};

// Textures whose size follows the picture.
struct Targets {
    uint32_t width = 0, height = 0;
    id<MTLTexture> color, depth;  // multisampled, exist only in tile memory
    id<MTLTexture> hdr;           // resolved scene
    id<MTLTexture> mirrorColor, mirrorDepth;  // like color and depth, at half the resolution
    id<MTLTexture> mirror;        // the scene reflected in the water, with mips
    std::array<id<MTLTexture>, kBloomLevels> bloom;
    id<MTLTexture> finished;      // the picture before it is placed on the output, nil if it is drawn there directly
    id<MTLResidencySet> residency;
};

// Everything one frame in flight owns, so the CPU never writes what the GPU still reads.
struct FrameSlot {
    id<MTL4CommandAllocator> allocator;
    id<MTL4CommandBuffer> commands;
    std::unique_ptr<ConstantArena> arena;
    id<MTLBuffer> overlay;
    id<MTLResidencySet> residency;
    id<MTLTexture> target, atlas;  // kept alive until the frame is done
    id<MTL4CounterHeap> timestamps;
    uint64_t submission = 0;
    // Brightness the GPU measures: a weighted sum of log2 luminance, and the sum of weights.
    id<MTLBuffer> meter;
    uint32_t meterScene = 0;  // 0 if the frame showed no map
    float meterExposure = 1;
    double time = 0;
};

enum Timestamp : NSUInteger { kFrameStart, kWavesEnd, kMirrorEnd, kMainEnd, kBloomEnd, kPostEnd, kTimestampCount };

simd_float3 directionOf(float yaw, float pitch) {
    const float y = yaw * float(M_PI) / 180, p = pitch * float(M_PI) / 180;
    return {std::cos(p) * std::cos(y), std::cos(p) * std::sin(y), -std::sin(p)};
}

// The camera on the other side of the water, whose image is the reflection as the real one sees it.
gpu::Frame mirrored(const gpu::Frame& frame, float waterHeight) {
    const auto flip = [](simd_float3 v) { return simd_float3{v.x, v.y, -v.z}; };
    gpu::Frame result = frame;
    result.eye.z = 2 * waterHeight - frame.eye.z;
    result.forward = flip(frame.forward);
    result.right = flip(frame.right);
    result.up = flip(frame.up);
    result.clipFromRelative.columns[2] = -frame.clipFromRelative.columns[2];
    result.targetSize = frame.targetSize / 2;
    result.pixelAngle = frame.pixelAngle * 2;
    return result;
}

class MetalRenderer final : public Renderer, public Diagnostics {
public:
    bool initialize(id<MTLDevice> device, MTLPixelFormat output, std::string& error);

    bool loadMap(const std::string& path, std::string& error) override;
    void draw(id<MTLTexture> target, id<CAMetalDrawable> drawable, const View& view, const Ghost& ghost, const Overlay& overlay,
              const RenderSettings& settings, std::function<void(const FrameStats&)> done) override;
    void waitIdle() override { gpu_->waitFor(gpu_->submitted); }

    void setAdaptation(bool enabled) override { adaptation_.setEnabled(enabled); }
    void setPassTiming(bool enabled) override { passTiming_ = enabled; }
    PassTimes passTimes() const override;

private:
    bool createPipelines(MTLPixelFormat output, std::string& error);
    bool createAssets(std::string& error);
    void createGhost();
    void resize(uint32_t width, uint32_t height, bool placed);
    gpu::Frame frameConstants(const View& view, const RenderSettings& settings) const;
    void prepareSlot(FrameSlot& slot, id<MTLTexture> target, const Overlay& overlay);

    void encodeWaves(FrameSlot& slot);
    DrawCounts drawOpaque(id<MTL4RenderCommandEncoder> encoder, const Frustum& frustum, simd_float3 eye, const uint32_t* seen,
                          id<MTLRenderPipelineState> cutout);
    DrawCounts encodeMirror(FrameSlot& slot, const gpu::Frame& frame);
    DrawCounts encodeMain(FrameSlot& slot, const gpu::Frame& frame, const Ghost& ghost);
    void encodeGhost(id<MTL4RenderCommandEncoder> encoder, FrameSlot& slot, const gpu::Frame& frame, const Ghost& ghost);
    void encodeMeter(id<MTL4ComputeCommandEncoder> encoder, FrameSlot& slot);
    void encodeBloom(id<MTL4ComputeCommandEncoder> encoder, FrameSlot& slot);
    id<MTL4RenderCommandEncoder> beginFlat(FrameSlot& slot, id<MTLTexture> target, MTLLoadAction load);
    void encodePost(FrameSlot& slot, const Overlay& overlay, const RenderSettings& settings);
    void mark(FrameSlot& slot, Timestamp point);

    std::unique_ptr<Gpu> gpu_;
    Pipelines pipelines_{};
    SharedAssets assets_{};
    id<MTLDepthStencilState> ghostEqual_ = nil;
    id<MTLResidencySet> residency_ = nil;  // of the renderer's own long-lived resources
    id<MTL4ArgumentTable> table_ = nil, computeTable_ = nil;
    id<MTLBuffer> ghostVertices_ = nil, ghostIndices_ = nil;
    Targets targets_{};
    std::array<FrameSlot, kFramesInFlight> slots_;
    uint64_t frameIndex_ = 0;
    std::unique_ptr<MapScene> map_;
    Adaptation adaptation_;
    bool passTiming_ = false;
    MTLPixelFormat output_ = MTLPixelFormatInvalid;
};

id<MTLDepthStencilState> depthState(id<MTLDevice> device, MTLCompareFunction compare, bool write) {
    MTLDepthStencilDescriptor* descriptor = [MTLDepthStencilDescriptor new];
    descriptor.depthCompareFunction = compare;
    descriptor.depthWriteEnabled = write;
    return [device newDepthStencilStateWithDescriptor:descriptor];
}

bool MetalRenderer::createPipelines(MTLPixelFormat output, std::string& error) {
    using Blend = RenderPipelineInfo::Blend;
    using For = RenderPipelineInfo::For;
    Pipelines& p = pipelines_;
    error.clear();
    p.opaque = gpu_->renderPipeline({.vertex = @"worldVertex", .fragment = @"opaqueFragment", .color = kSceneFormat, .samples = kSamples}, error);
    p.cutout = gpu_->renderPipeline({.vertex = @"worldVertex", .fragment = @"cutoutFragment", .color = kSceneFormat, .samples = kSamples}, error);
    p.glass = gpu_->renderPipeline({.vertex = @"worldVertex", .fragment = @"glassFragment", .color = kSceneFormat, .blend = Blend::DualSource, .samples = kSamples}, error);
    p.water = gpu_->renderPipeline({.vertex = @"worldVertex", .fragment = @"waterFragment", .color = kSceneFormat, .blend = Blend::Water, .samples = kSamples}, error);
    p.mirrorOpaque = gpu_->renderPipeline({.vertex = @"mirrorVertex", .fragment = @"opaqueFragment", .color = kSceneFormat, .samples = kSamples, .view = For::Mirror}, error);
    p.mirrorCutout = gpu_->renderPipeline({.vertex = @"mirrorVertex", .fragment = @"cutoutFragment", .color = kSceneFormat, .samples = kSamples, .view = For::Mirror}, error);
    p.mirrorSky = gpu_->renderPipeline({.vertex = @"skyVertex", .fragment = @"skyFragment", .color = kSceneFormat, .samples = kSamples, .view = For::Mirror}, error);
    p.sky = gpu_->renderPipeline({.vertex = @"skyVertex", .fragment = @"skyFragment", .color = kSceneFormat, .samples = kSamples}, error);
    p.ghostDepth = gpu_->renderPipeline({.vertex = @"ghostVertex", .fragment = nil, .color = kSceneFormat, .blend = Blend::DepthOnly, .samples = kSamples}, error);
    p.ghost = gpu_->renderPipeline({.vertex = @"ghostVertex", .fragment = @"ghostFragment", .color = kSceneFormat, .blend = Blend::Premultiplied, .samples = kSamples}, error);
    p.resolve = gpu_->tilePipeline(@"resolveTile", kSceneFormat, kSamples, error);
    p.post = gpu_->renderPipeline({.vertex = @"postVertex", .fragment = @"postFragment", .color = output}, error);
    p.placed = gpu_->renderPipeline({.vertex = @"postVertex", .fragment = @"placedFragment", .color = output}, error);
    p.overlay = gpu_->renderPipeline({.vertex = @"overlayVertex", .fragment = @"overlayFragment", .color = output, .blend = Blend::Premultiplied}, error);
    p.waves = gpu_->computePipeline(@"simulateWaves", error);
    p.meter = gpu_->computePipeline(@"meterScene", error);
    p.bloomFirst = gpu_->computePipeline(@"bloomFirst", error);
    p.bloomDown = gpu_->computePipeline(@"bloomDown", error);
    p.bloomUp = gpu_->computePipeline(@"bloomUp", error);

    SharedAssets& a = assets_;
    a.textures.importNormals = gpu_->computePipeline(@"importNormals", error);
    a.textures.reduceNormals = gpu_->computePipeline(@"reduceNormals", error);
    a.captureOpaque = gpu_->renderPipeline({.vertex = @"worldVertex", .fragment = @"opaqueFragment", .color = kSceneFormat, .samples = kSamples, .view = For::Probe}, error);
    a.captureCutout = gpu_->renderPipeline({.vertex = @"worldVertex", .fragment = @"cutoutFragment", .color = kSceneFormat, .samples = kSamples, .view = For::Probe}, error);
    a.captureSky = gpu_->renderPipeline({.vertex = @"skyVertex", .fragment = @"skyFragment", .color = kSceneFormat, .samples = kSamples, .view = For::Probe}, error);
    a.shadowRaster = gpu_->renderPipeline({.vertex = @"shadowVertex", .fragment = nil}, error);
    a.shadowPlanes = gpu_->renderPipeline({.vertex = @"shadowVertex", .fragment = @"shadowPlaneFragment", .color = kShadowPlaneFormat}, error);
    a.summarizeShadowBlocks = gpu_->computePipeline(@"summarizeShadowBlocks", error);
    a.classifyShadowCells = gpu_->computePipeline(@"classifyShadowCells", error);
    a.measureShadowGaps = gpu_->computePipeline(@"measureShadowGaps", error);
    a.skyToCube = gpu_->computePipeline(@"skyToCube", error);
    a.prefilterCube = gpu_->computePipeline(@"prefilterCube", error);
    a.projectIrradiance = gpu_->computePipeline(@"projectIrradiance", error);
    // Depth is reversed: 1 at the near plane, 0 at infinity.
    a.depthWrite = depthState(gpu_->device, MTLCompareFunctionGreater, true);
    a.depthTest = depthState(gpu_->device, MTLCompareFunctionGreaterEqual, false);
    a.shadowDepth = depthState(gpu_->device, MTLCompareFunctionLess, true);
    ghostEqual_ = depthState(gpu_->device, MTLCompareFunctionEqual, false);
    return error.empty();
}

bool MetalRenderer::createAssets(std::string& error) {
    id<MTLDevice> device = gpu_->device;
    const auto texture = [&](MTLPixelFormat format, uint32_t size, bool mipmapped, MTLTextureUsage usage, MTLStorageMode storage, NSString* label) {
        MTLTextureDescriptor* descriptor = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:format width:size height:size mipmapped:mipmapped];
        descriptor.usage = usage;
        descriptor.storageMode = storage;
        id<MTLTexture> result = [device newTextureWithDescriptor:descriptor];
        result.label = label;
        [residency_ addAllocation:result];
        return result;
    };
    const MTLTextureUsage computed = MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite;
    assets_.environmentBrdf = texture(MTLPixelFormatRG16Float, 128, false, computed, MTLStorageModePrivate, @"environment brdf");
    assets_.waves = texture(MTLPixelFormatRGBA16Float, kWaveTexels, true, computed, MTLStorageModePrivate, @"waves");
    assets_.white = texture(MTLPixelFormatRGBA8Unorm, 1, false, MTLTextureUsageShaderRead, MTLStorageModeShared, @"white");
    const uint32_t white = 0xFFFFFFFF;
    [assets_.white replaceRegion:MTLRegionMake2D(0, 0, 1, 1) mipmapLevel:0 withBytes:&white bytesPerRow:4];
    createGhost();

    id<MTLComputePipelineState> integrate = gpu_->computePipeline(@"integrateBrdf", error);
    if (!integrate) return false;
    return gpu_->run(@"environment brdf", residency_, error, [&](id<MTL4CommandBuffer> commands, ConstantArena&) {
        id<MTL4ComputeCommandEncoder> encoder = [commands computeCommandEncoder];
        [encoder setComputePipelineState:integrate];
        [encoder setArgumentTable:computeTable_];
        [computeTable_ setTexture:assets_.environmentBrdf.gpuResourceID atIndex:0];
        [encoder dispatchThreads:MTLSizeMake(128, 128, 1) threadsPerThreadgroup:MTLSizeMake(8, 8, 1)];
        [encoder endEncoding];
    });
}

void MetalRenderer::createGhost() {
    const GhostMesh mesh = buildGhostMesh();
    static_assert(sizeof(GhostMesh::Vertex) == 24);
    ghostVertices_ = gpu_->newBuffer(mesh.vertices.size() * sizeof(GhostMesh::Vertex), @"ghost vertices");
    std::memcpy(ghostVertices_.contents, mesh.vertices.data(), mesh.vertices.size() * sizeof(GhostMesh::Vertex));
    ghostIndices_ = gpu_->newBuffer(mesh.indices.size() * sizeof(uint32_t), @"ghost indices");
    std::memcpy(ghostIndices_.contents, mesh.indices.data(), mesh.indices.size() * sizeof(uint32_t));
    [residency_ addAllocation:ghostVertices_];
    [residency_ addAllocation:ghostIndices_];
}

bool MetalRenderer::initialize(id<MTLDevice> device, MTLPixelFormat output, std::string& error) {
    gpu_ = Gpu::create(device, error);
    if (!gpu_) return false;
    output_ = output;
    residency_ = gpu_->newResidencySet(@"renderer");
    table_ = gpu_->newArgumentTable();
    computeTable_ = gpu_->newArgumentTable();
    if (!createPipelines(output, error) || !createAssets(error)) return false;
    for (FrameSlot& slot : slots_) {
        slot.allocator = [device newCommandAllocator];
        slot.commands = [device newCommandBuffer];
        slot.arena = std::make_unique<ConstantArena>(device, 64 << 10);
        slot.residency = gpu_->newResidencySet(@"frame");
        slot.meter = gpu_->newBuffer(2 * sizeof(float), @"meter");
        [residency_ addAllocation:slot.arena->buffer()];
        [residency_ addAllocation:slot.meter];
        MTL4CounterHeapDescriptor* counters = [MTL4CounterHeapDescriptor new];
        counters.type = MTL4CounterHeapTypeTimestamp;
        counters.count = kTimestampCount;
        slot.timestamps = [device newCounterHeapWithDescriptor:counters error:nil];
    }
    [residency_ commit];
    [gpu_->queue addResidencySet:residency_];
    return true;
}

bool MetalRenderer::loadMap(const std::string& path, std::string& error) {
    std::unique_ptr<MapScene> loaded;
    @autoreleasepool {
        loaded = MapScene::load(*gpu_, assets_, path, error);
    }
    if (!loaded) return false;
    waitIdle();
    if (map_) [gpu_->queue removeResidencySet:map_->residency];
    map_ = std::move(loaded);
    adaptation_.cut();
    [gpu_->queue addResidencySet:map_->residency];
    [map_->residency requestResidency];
    return true;
}

void MetalRenderer::resize(uint32_t width, uint32_t height, bool placed) {
    if (targets_.width == width && targets_.height == height && (targets_.finished != nil) == placed) return;
    waitIdle();
    if (targets_.residency) [gpu_->queue removeResidencySet:targets_.residency];
    targets_ = {.width = width, .height = height};
    targets_.residency = gpu_->newResidencySet(@"targets");
    const uint32_t mirrorWidth = std::max(width / 2, 1u), mirrorHeight = std::max(height / 2, 1u);
    const auto multisampled = [&](MTLPixelFormat format, uint32_t w, uint32_t h, NSString* label) {
        MTLTextureDescriptor* descriptor = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:format width:w height:h mipmapped:NO];
        descriptor.textureType = MTLTextureType2DMultisample;
        descriptor.sampleCount = kSamples;
        descriptor.storageMode = MTLStorageModeMemoryless;
        descriptor.usage = MTLTextureUsageRenderTarget;
        id<MTLTexture> texture = [gpu_->device newTextureWithDescriptor:descriptor];
        texture.label = label;
        return texture;
    };
    const auto stored = [&](uint32_t w, uint32_t h, bool mipmapped, MTLTextureUsage usage, NSString* label, MTLPixelFormat format = kSceneFormat) {
        MTLTextureDescriptor* descriptor = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:format width:w height:h mipmapped:mipmapped];
        descriptor.storageMode = MTLStorageModePrivate;
        descriptor.usage = usage;
        id<MTLTexture> texture = [gpu_->device newTextureWithDescriptor:descriptor];
        texture.label = label;
        [targets_.residency addAllocation:texture];
        return texture;
    };
    constexpr MTLTextureUsage rendered = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
    targets_.color = multisampled(kSceneFormat, width, height, @"scene colour");
    targets_.depth = multisampled(kDepthFormat, width, height, @"scene depth");
    targets_.hdr = stored(width, height, false, rendered, @"scene resolved");
    targets_.mirrorColor = multisampled(kSceneFormat, mirrorWidth, mirrorHeight, @"mirror colour");
    targets_.mirrorDepth = multisampled(kDepthFormat, mirrorWidth, mirrorHeight, @"mirror depth");
    targets_.mirror = stored(mirrorWidth, mirrorHeight, true, rendered, @"mirror");
    for (uint32_t i = 0; i < kBloomLevels; ++i) {
        targets_.bloom[i] = stored(std::max(width >> (i + 1), 1u), std::max(height >> (i + 1), 1u), false, MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite, @"bloom");
    }
    if (placed) targets_.finished = stored(width, height, false, rendered, @"finished picture", output_);
    [targets_.residency commit];
    [gpu_->queue addResidencySet:targets_.residency];
}

gpu::Frame MetalRenderer::frameConstants(const View& view, const RenderSettings& settings) const {
    const float width = float(targets_.width), height = float(targets_.height);
    const float halfHeight = std::tan(view.fovY * float(M_PI) / 360);
    const simd_float3 forward = directionOf(view.yaw, view.pitch);
    const float yaw = view.yaw * float(M_PI) / 180, roll = view.roll * float(M_PI) / 180;
    const simd_float3 levelRight = {std::sin(yaw), -std::cos(yaw), 0};
    const simd_float3 levelUp = simd_cross(levelRight, forward);
    // Positive roll tilts the head to the right, as in Source.
    const simd_float3 right = levelRight * std::cos(roll) - levelUp * std::sin(roll);
    const simd_float3 up = levelUp * std::cos(roll) + levelRight * std::sin(roll);

    gpu::Frame frame{};
    frame.eye = {view.eye.x, view.eye.y, view.eye.z};
    frame.forward = forward;
    frame.right = right * halfHeight * width / height;
    frame.up = up * halfHeight;
    frame.clipFromRelative = simd_transpose(simd_matrix(
        simd_make_float4(right * height / (halfHeight * width), 0), simd_make_float4(up / halfHeight, 0),
        simd_make_float4(0, 0, 0, kNearPlane), simd_make_float4(forward, 0)));
    frame.targetSize = {width, height};
    frame.pixelAngle = 2 * halfHeight / height;
    frame.time = float(std::fmod(view.time, 16384));
    const float opening = adaptation_.stops() * (map_ ? 1 - map_->steadiness : 1);
    frame.exposure = (map_ ? map_->exposure : 1) * std::exp2(settings.exposureStops + opening);
    frame.headroom = std::clamp(settings.edrHeadroom, 1.0f, kHighestHeadroom);
    frame.bloomStrength = settings.bloom ? kBloomStrength : 0;
    frame.noise = uint32_t(int64_t(view.time * 240));
    frame.mirror = targets_.mirror.gpuResourceID;
    frame.hasMirror = map_ && !map_->water.empty() && frame.eye.z > map_->waterHeight;
    return frame;
}

void MetalRenderer::prepareSlot(FrameSlot& slot, id<MTLTexture> target, const Overlay& overlay) {
    gpu_->waitFor(slot.submission);
    [slot.allocator reset];
    slot.arena->reset();
    auto* meter = static_cast<float*>(slot.meter.contents);
    if (slot.meterScene) adaptation_.measured(meter[0] / meter[1] + std::log2(slot.meterExposure), slot.meterScene, slot.time);
    meter[0] = meter[1] = 0;
    const size_t overlayBytes = overlay.quads.size_bytes();
    const bool grow = slot.overlay.length < overlayBytes;
    if (grow) slot.overlay = gpu_->newBuffer(overlayBytes * 2, @"overlay quads");
    if (overlayBytes > 0) std::memcpy(slot.overlay.contents, overlay.quads.data(), overlayBytes);
    if (grow || slot.target != target || slot.atlas != overlay.atlas) {
        slot.target = target;
        slot.atlas = overlay.atlas;
        [slot.residency removeAllAllocations];
        [slot.residency addAllocation:target];
        if (overlay.atlas) [slot.residency addAllocation:overlay.atlas];
        if (slot.overlay) [slot.residency addAllocation:slot.overlay];
        [slot.residency commit];
    }
}

void MetalRenderer::mark(FrameSlot& slot, Timestamp point) {
    if (passTiming_) [slot.commands writeTimestampIntoHeap:slot.timestamps atIndex:point];
}

void MetalRenderer::encodeWaves(FrameSlot& slot) {
    id<MTL4ComputeCommandEncoder> encoder = [slot.commands computeCommandEncoder];
    encoder.label = @"waves";
    waitForEarlierWork(encoder, MTLStageDispatch | MTLStageBlit);
    [encoder setComputePipelineState:pipelines_.waves];
    [encoder setArgumentTable:computeTable_];
    [computeTable_ setTexture:assets_.waves.gpuResourceID atIndex:0];
    [encoder dispatchThreads:MTLSizeMake(kWaveTexels, kWaveTexels, 1) threadsPerThreadgroup:MTLSizeMake(8, 8, 1)];
    [encoder barrierAfterEncoderStages:MTLStageDispatch beforeEncoderStages:MTLStageBlit visibilityOptions:MTL4VisibilityOptionDevice];
    [encoder generateMipmapsForTexture:assets_.waves];
    [encoder endEncoding];
}

void MetalRenderer::encodeGhost(id<MTL4RenderCommandEncoder> encoder, FrameSlot& slot, const gpu::Frame& frame, const Ghost& ghost) {
    const float yaw = ghost.yaw * float(M_PI) / 180;
    const GhostUniforms uniforms = {simd_float3{ghost.origin.x, ghost.origin.y, ghost.origin.z} - frame.eye,
                                    {std::cos(yaw), std::sin(yaw)}, ghost.height, std::min(ghost.opacity, 1.0f)};
    [table_ setAddress:slot.arena->push(uniforms) atIndex:kSlotPass];
    [table_ setAddress:ghostVertices_.gpuAddress atIndex:kSlotExtra];
    [encoder setCullMode:MTLCullModeBack];
    const auto drawFigure = [&] {
        [encoder drawIndexedPrimitives:MTLPrimitiveTypeTriangle indexCount:ghostIndices_.length / 4 indexType:MTLIndexTypeUInt32
                           indexBuffer:ghostIndices_.gpuAddress indexBufferLength:ghostIndices_.length];
    };
    // Depth first, so that limbs do not show through each other.
    [encoder setRenderPipelineState:pipelines_.ghostDepth];
    [encoder setDepthStencilState:assets_.depthWrite];
    drawFigure();
    [encoder setRenderPipelineState:pipelines_.ghost];
    [encoder setDepthStencilState:ghostEqual_];
    drawFigure();
}

// Expects the pipeline, depth state and winding to be set.
DrawCounts MetalRenderer::drawOpaque(id<MTL4RenderCommandEncoder> encoder, const Frustum& frustum, simd_float3 eye, const uint32_t* seen,
                                     id<MTLRenderPipelineState> cutout) {
    [encoder setCullMode:MTLCullModeBack];
    DrawCounts counts = map_->drawVisible(encoder, map_->opaque, frustum, eye, seen);
    [encoder setCullMode:MTLCullModeNone];
    counts += map_->drawVisible(encoder, map_->twoSided, frustum, eye, seen);
    if (map_->cutout.empty()) return counts;
    [encoder setRenderPipelineState:cutout];
    counts += map_->drawVisible(encoder, map_->cutout, frustum, eye, seen);
    return counts;
}

DrawCounts MetalRenderer::encodeMirror(FrameSlot& slot, const gpu::Frame& frame) {
    const gpu::Frame view = mirrored(frame, map_->waterHeight);
    MTL4RenderPassDescriptor* pass = [MTL4RenderPassDescriptor new];
    pass.colorAttachments[0].texture = targets_.mirrorColor;
    pass.colorAttachments[0].resolveTexture = targets_.mirror;
    pass.colorAttachments[0].loadAction = MTLLoadActionDontCare;
    pass.colorAttachments[0].storeAction = MTLStoreActionMultisampleResolve;
    pass.depthAttachment.texture = targets_.mirrorDepth;
    pass.depthAttachment.loadAction = MTLLoadActionClear;
    pass.depthAttachment.clearDepth = 0;
    pass.depthAttachment.storeAction = MTLStoreActionDontCare;
    id<MTL4RenderCommandEncoder> encoder = [slot.commands renderCommandEncoderWithDescriptor:pass];
    encoder.label = @"mirror";
    [table_ setAddress:slot.arena->push(view) atIndex:kSlotFrame];
    [table_ setAddress:map_->scene.gpuAddress atIndex:kSlotScene];
    [encoder setArgumentTable:table_ atStages:MTLRenderStageVertex | MTLRenderStageFragment];
    [encoder setRenderPipelineState:pipelines_.mirrorOpaque];
    [encoder setDepthStencilState:assets_.depthWrite];
    [encoder setFrontFacingWinding:MTLWindingClockwise];
    Frustum frustum = Frustum::of(view);
    frustum.floor = map_->waterHeight;
    const DrawCounts counts = drawOpaque(encoder, frustum, view.eye, map_->seenFrom(frame.eye), pipelines_.mirrorCutout);
    [encoder setDepthStencilState:assets_.depthTest];
    [encoder setRenderPipelineState:pipelines_.mirrorSky];
    [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
    [encoder endEncoding];

    id<MTL4ComputeCommandEncoder> mips = [slot.commands computeCommandEncoder];
    mips.label = @"mirror mips";
    waitForEarlierWork(mips, MTLStageBlit);
    [mips generateMipmapsForTexture:targets_.mirror];
    [mips endEncoding];
    return counts;
}

DrawCounts MetalRenderer::encodeMain(FrameSlot& slot, const gpu::Frame& frame, const Ghost& ghost) {
    MTL4RenderPassDescriptor* pass = [MTL4RenderPassDescriptor new];
    pass.colorAttachments[0].texture = targets_.color;
    pass.colorAttachments[0].resolveTexture = targets_.hdr;
    pass.colorAttachments[0].loadAction = map_ ? MTLLoadActionDontCare : MTLLoadActionClear;
    pass.colorAttachments[0].storeAction = MTLStoreActionMultisampleResolve;
    pass.depthAttachment.texture = targets_.depth;
    pass.depthAttachment.loadAction = MTLLoadActionClear;
    pass.depthAttachment.clearDepth = 0;
    pass.depthAttachment.storeAction = MTLStoreActionDontCare;
    pass.tileWidth = kTileWidth;
    pass.tileHeight = kTileHeight;
    id<MTL4RenderCommandEncoder> encoder = [slot.commands renderCommandEncoderWithDescriptor:pass];
    encoder.label = @"scene";
    waitForEarlierWork(encoder, MTLStageFragment | MTLStageTile);
    [encoder setArgumentTable:table_ atStages:MTLRenderStageVertex | MTLRenderStageFragment | MTLRenderStageTile];

    DrawCounts total;
    if (map_) {
        const Frustum frustum = Frustum::of(frame);
        const uint32_t* const seen = map_->seenFrom(frame.eye);
        const auto drawItems = [&](std::span<const DrawItem> items) {
            total += map_->drawVisible(encoder, items, frustum, frame.eye, seen);
        };
        [table_ setAddress:map_->scene.gpuAddress atIndex:kSlotScene];
        [encoder setRenderPipelineState:pipelines_.opaque];
        [encoder setDepthStencilState:assets_.depthWrite];
        [encoder setFrontFacingWinding:MTLWindingCounterClockwise];
        total += drawOpaque(encoder, frustum, frame.eye, seen, pipelines_.cutout);

        [encoder setDepthStencilState:assets_.depthTest];
        [encoder setRenderPipelineState:pipelines_.sky];
        [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
        if (!map_->water.empty()) {
            [encoder setRenderPipelineState:pipelines_.water];
            drawItems(map_->water);
        }
        if (!map_->glass.empty()) {
            std::vector<DrawItem> sorted = map_->glass;
            const auto distance = [&](const DrawItem& item) {
                const Vec3 center = (item.bounds.min + item.bounds.max) * 0.5f;
                return simd_distance_squared(simd_float3{center.x, center.y, center.z}, frame.eye);
            };
            std::sort(sorted.begin(), sorted.end(), [&](const DrawItem& a, const DrawItem& b) { return distance(a) > distance(b); });
            [encoder setRenderPipelineState:pipelines_.glass];
            drawItems(sorted);
        }
        if (ghost.opacity > 0) encodeGhost(encoder, slot, frame, ghost);
    }
    [encoder setRenderPipelineState:pipelines_.resolve];
    [encoder dispatchThreadsPerTile:MTLSizeMake(kTileWidth, kTileHeight, 1)];
    [encoder endEncoding];
    return total;
}

void MetalRenderer::encodeMeter(id<MTL4ComputeCommandEncoder> encoder, FrameSlot& slot) {
    [encoder setComputePipelineState:pipelines_.meter];
    [computeTable_ setTexture:targets_.hdr.gpuResourceID atIndex:0];
    [computeTable_ setAddress:slot.meter.gpuAddress atIndex:kSlotPass];
    [encoder dispatchThreads:MTLSizeMake(16, 16, 1) threadsPerThreadgroup:MTLSizeMake(16, 16, 1)];
}

void MetalRenderer::encodeBloom(id<MTL4ComputeCommandEncoder> encoder, FrameSlot& slot) {
    const auto filter = [&](id<MTLComputePipelineState> pipeline, id<MTLTexture> source, id<MTLTexture> target) {
        [encoder setComputePipelineState:pipeline];
        [computeTable_ setTexture:source.gpuResourceID atIndex:0];
        [computeTable_ setTexture:target.gpuResourceID atIndex:1];
        [encoder dispatchThreads:MTLSizeMake(target.width, target.height, 1) threadsPerThreadgroup:MTLSizeMake(8, 8, 1)];
        [encoder barrierAfterEncoderStages:MTLStageDispatch beforeEncoderStages:MTLStageDispatch visibilityOptions:MTL4VisibilityOptionDevice];
    };
    const auto& levels = targets_.bloom;
    filter(pipelines_.bloomFirst, targets_.hdr, levels[0]);
    for (uint32_t i = 1; i < kBloomLevels; ++i) filter(pipelines_.bloomDown, levels[i - 1], levels[i]);
    [computeTable_ setAddress:slot.arena->push(0.72f) atIndex:kSlotPass];
    for (uint32_t i = kBloomLevels - 1; i > 0; --i) filter(pipelines_.bloomUp, levels[i], levels[i - 1]);
}

id<MTL4RenderCommandEncoder> MetalRenderer::beginFlat(FrameSlot& slot, id<MTLTexture> target, MTLLoadAction load) {
    MTL4RenderPassDescriptor* pass = [MTL4RenderPassDescriptor new];
    pass.colorAttachments[0].texture = target;
    pass.colorAttachments[0].loadAction = load;
    pass.colorAttachments[0].clearColor = MTLClearColorMake(0, 0, 0, 1);
    pass.colorAttachments[0].storeAction = MTLStoreActionStore;
    id<MTL4RenderCommandEncoder> encoder = [slot.commands renderCommandEncoderWithDescriptor:pass];
    waitForEarlierWork(encoder, MTLStageFragment);
    [encoder setArgumentTable:table_ atStages:MTLRenderStageVertex | MTLRenderStageFragment];
    return encoder;
}

void MetalRenderer::encodePost(FrameSlot& slot, const Overlay& overlay, const RenderSettings& settings) {
    id<MTLTexture> finished = targets_.finished;
    id<MTL4RenderCommandEncoder> encoder = beginFlat(slot, finished ?: slot.target, MTLLoadActionDontCare);
    encoder.label = @"post";
    [encoder setRenderPipelineState:pipelines_.post];
    [table_ setTexture:targets_.hdr.gpuResourceID atIndex:0];
    [table_ setTexture:(settings.bloom ? targets_.bloom[0] : assets_.white).gpuResourceID atIndex:1];
    [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
    if (finished) {
        [encoder endEncoding];
        encoder = beginFlat(slot, slot.target, MTLLoadActionClear);
        encoder.label = @"placement";
        const Placement& p = *settings.placement;
        [encoder setViewport:{double(p.x), double(p.y), double(p.shownWidth), double(p.shownHeight), 0, 1}];
        [encoder setRenderPipelineState:pipelines_.placed];
        [table_ setTexture:finished.gpuResourceID atIndex:0];
        [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
        [encoder setViewport:{0, 0, double(slot.target.width), double(slot.target.height), 0, 1}];
    }
    if (!overlay.quads.empty()) {
        [encoder setRenderPipelineState:pipelines_.overlay];
        [table_ setTexture:(overlay.atlas ? overlay.atlas : assets_.white).gpuResourceID atIndex:0];
        [table_ setAddress:slot.overlay.gpuAddress atIndex:kSlotPass];
        [encoder drawPrimitives:MTLPrimitiveTypeTriangleStrip vertexStart:0 vertexCount:4 instanceCount:overlay.quads.size()];
    }
    [encoder endEncoding];
}

void MetalRenderer::draw(id<MTLTexture> target, id<CAMetalDrawable> drawable, const View& view, const Ghost& ghost, const Overlay& overlay,
                         const RenderSettings& settings, std::function<void(const FrameStats&)> done) {
    @autoreleasepool {
        if (const auto& p = settings.placement) resize(p->width, p->height, true);
        else resize(uint32_t(target.width), uint32_t(target.height), false);
        FrameSlot& slot = slots_[frameIndex_++ % kFramesInFlight];
        prepareSlot(slot, target, overlay);

        slot.time = view.time;
        slot.meterScene = map_ ? adaptation_.beginFrame(view.eye) : 0;
        slot.meterExposure = map_ ? map_->exposure : 1;
        gpu::Frame frame = frameConstants(view, settings);
        frame.overlaySize = {float(target.width), float(target.height)};
        [slot.commands beginCommandBufferWithAllocator:slot.allocator];
        [slot.commands useResidencySet:slot.residency];
        if (drawable) [slot.commands useResidencySet:drawable.layer.residencySet];
        const MTLGPUAddress frameAddress = slot.arena->push(frame);
        [computeTable_ setAddress:frameAddress atIndex:kSlotFrame];
        const bool waterVisible = map_ && map_->seesWater(Frustum::of(frame), frame.eye);

        mark(slot, kFrameStart);
        if (map_ && !map_->water.empty()) encodeWaves(slot);
        mark(slot, kWavesEnd);
        DrawCounts counts;
        if (waterVisible && frame.hasMirror) counts += encodeMirror(slot, frame);
        mark(slot, kMirrorEnd);
        [table_ setAddress:frameAddress atIndex:kSlotFrame];
        counts += encodeMain(slot, frame, ghost);
        mark(slot, kMainEnd);
        id<MTL4ComputeCommandEncoder> glare = [slot.commands computeCommandEncoder];
        glare.label = @"meter and bloom";
        waitForEarlierWork(glare, MTLStageDispatch);
        [glare setArgumentTable:computeTable_];
        encodeMeter(glare, slot);
        if (settings.bloom) encodeBloom(glare, slot);
        [glare endEncoding];
        mark(slot, kBloomEnd);
        encodePost(slot, overlay, settings);
        mark(slot, kPostEnd);
        [slot.commands endCommandBuffer];

        MTL4CommitOptions* options = [MTL4CommitOptions new];
        [options addFeedbackHandler:^(id<MTL4CommitFeedback> feedback) {
            if (!done) return;
            done({.gpuMs = (feedback.GPUEndTime - feedback.GPUStartTime) * 1000, .draws = counts.draws, .triangles = counts.triangles,
                  .failed = feedback.error != nil});
        }];
        if (drawable) [gpu_->queue waitForDrawable:drawable];
        gpu_->commit(slot.commands, options);
        slot.submission = gpu_->submitted;
        if (drawable) {
            [gpu_->queue signalDrawable:drawable];
            [drawable present];
        }
    }
}

PassTimes MetalRenderer::passTimes() const {
    if (frameIndex_ == 0) return {};
    const FrameSlot& slot = slots_[(frameIndex_ - 1) % kFramesInFlight];
    NSData* data = [slot.timestamps resolveCounterRange:NSMakeRange(0, kTimestampCount)];
    const auto* entries = static_cast<const MTL4TimestampHeapEntry*>(data.bytes);
    const double msPerTick = 1000.0 / double([gpu_->device queryTimestampFrequency]);
    const auto span = [&](Timestamp from, Timestamp to) { return double(entries[to].timestamp - entries[from].timestamp) * msPerTick; };
    return {span(kFrameStart, kWavesEnd), span(kWavesEnd, kMirrorEnd), span(kMirrorEnd, kMainEnd), span(kMainEnd, kBloomEnd), span(kBloomEnd, kPostEnd)};
}

}  // namespace

std::unique_ptr<Renderer> Renderer::create(id<MTLDevice> device, MTLPixelFormat output, std::string& error) {
    auto renderer = std::make_unique<MetalRenderer>();
    if (!renderer->initialize(device, output, error)) return nullptr;
    return renderer;
}

}  // namespace bhop
