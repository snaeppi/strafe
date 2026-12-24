#include "gpu.h"

#include <cassert>
#include <cstring>

extern "C" const char bhop_metallib_begin[];
extern "C" const char bhop_metallib_end[];

namespace bhop {

void setFail(std::string& error, NSString* what, NSError* cause) {
    error = [NSString stringWithFormat:@"%@: %@", what, cause ? cause.localizedDescription : @"unknown reason"].UTF8String;
}

ConstantArena::ConstantArena(id<MTLDevice> device, size_t capacity)
    : buffer_([device newBufferWithLength:capacity options:MTLResourceStorageModeShared]) {
    buffer_.label = @"constants";
}

MTLGPUAddress ConstantArena::pushBytes(const void* bytes, size_t size) {
    const size_t offset = (used_ + 255) & ~size_t(255);
    assert(offset + size <= buffer_.length);
    std::memcpy(static_cast<char*>(buffer_.contents) + offset, bytes, size);
    used_ = offset + size;
    return buffer_.gpuAddress + offset;
}

std::unique_ptr<Gpu> Gpu::create(id<MTLDevice> device, std::string& error) {
    if (![device supportsFamily:MTLGPUFamilyMetal4] || ![device supportsFamily:MTLGPUFamilyApple8]) {
        error = "This game needs an Apple GPU with Metal 4 (M2 or later).";
        return nullptr;
    }
    auto gpu = std::make_unique<Gpu>();
    gpu->device = device;
    gpu->queue = [device newMTL4CommandQueue];
    NSError* cause = nil;
    gpu->compiler = [device newCompilerWithDescriptor:[MTL4CompilerDescriptor new] error:&cause];
    if (!gpu->compiler) {
        setFail(error, @"Cannot create the shader compiler", cause);
        return nullptr;
    }
    dispatch_data_t data = dispatch_data_create(bhop_metallib_begin, size_t(bhop_metallib_end - bhop_metallib_begin),
                                                nil, ^{});
    gpu->library = [device newLibraryWithData:data error:&cause];
    if (!gpu->library) {
        setFail(error, @"Cannot load the shader library", cause);
        return nullptr;
    }
    gpu->timeline = [device newSharedEvent];
    gpu->loadAllocator_ = [device newCommandAllocator];
    gpu->loadArena_ = std::make_unique<ConstantArena>(device, 4 << 20);
    return gpu;
}

static MTL4LibraryFunctionDescriptor* function(id<MTLLibrary> library, NSString* name) {
    MTL4LibraryFunctionDescriptor* descriptor = [MTL4LibraryFunctionDescriptor new];
    descriptor.name = name;
    descriptor.library = library;
    return descriptor;
}

id<MTLComputePipelineState> Gpu::computePipeline(NSString* name, std::string& error) const {
    MTL4ComputePipelineDescriptor* descriptor = [MTL4ComputePipelineDescriptor new];
    descriptor.label = name;
    descriptor.computeFunctionDescriptor = function(library, name);
    NSError* cause = nil;
    id<MTLComputePipelineState> state = [compiler newComputePipelineStateWithDescriptor:descriptor compilerTaskOptions:nil error:&cause];
    if (!state) setFail(error, name, cause);
    return state;
}

id<MTLRenderPipelineState> Gpu::renderPipeline(const RenderPipelineInfo& info, std::string& error) const {
    MTL4RenderPipelineDescriptor* descriptor = [MTL4RenderPipelineDescriptor new];
    descriptor.label = info.fragment ? info.fragment : info.vertex;
    descriptor.vertexFunctionDescriptor = function(library, info.vertex);
    if (info.fragment) {
        MTLFunctionConstantValues* constants = [MTLFunctionConstantValues new];
        const bool capture = info.view == RenderPipelineInfo::For::Probe, mirror = info.view == RenderPipelineInfo::For::Mirror;
        [constants setConstantValue:&capture type:MTLDataTypeBool atIndex:0];
        [constants setConstantValue:&mirror type:MTLDataTypeBool atIndex:1];
        MTL4SpecializedFunctionDescriptor* specialized = [MTL4SpecializedFunctionDescriptor new];
        specialized.functionDescriptor = function(library, info.fragment);
        specialized.constantValues = constants;
        descriptor.fragmentFunctionDescriptor = specialized;
    }
    descriptor.rasterSampleCount = info.samples;
    if (info.color != MTLPixelFormatInvalid) {
        MTL4RenderPipelineColorAttachmentDescriptor* color = descriptor.colorAttachments[0];
        color.pixelFormat = info.color;
        using Blend = RenderPipelineInfo::Blend;
        if (info.blend == Blend::Premultiplied || info.blend == Blend::DualSource) {
            color.blendingState = MTL4BlendStateEnabled;
            color.sourceRGBBlendFactor = color.sourceAlphaBlendFactor = MTLBlendFactorOne;
            color.destinationRGBBlendFactor = info.blend == Blend::DualSource ? MTLBlendFactorSource1Color : MTLBlendFactorOneMinusSourceAlpha;
            color.destinationAlphaBlendFactor = MTLBlendFactorZero;
        }
        if (info.blend == Blend::Water) {
            // Destination alpha says how much of the surface to show, and stays as it is.
            color.blendingState = MTL4BlendStateEnabled;
            color.sourceRGBBlendFactor = MTLBlendFactorDestinationAlpha;
            color.destinationRGBBlendFactor = MTLBlendFactorSource1Color;
            color.sourceAlphaBlendFactor = MTLBlendFactorZero;
            color.destinationAlphaBlendFactor = MTLBlendFactorOne;
        }
        if (info.blend == Blend::DepthOnly) color.writeMask = MTLColorWriteMaskNone;
    }
    NSError* cause = nil;
    id<MTLRenderPipelineState> state = [compiler newRenderPipelineStateWithDescriptor:descriptor compilerTaskOptions:nil error:&cause];
    if (!state) setFail(error, descriptor.label, cause);
    return state;
}

id<MTLRenderPipelineState> Gpu::tilePipeline(NSString* name, MTLPixelFormat color, uint32_t samples, std::string& error) const {
    MTL4TileRenderPipelineDescriptor* descriptor = [MTL4TileRenderPipelineDescriptor new];
    descriptor.label = name;
    descriptor.tileFunctionDescriptor = function(library, name);
    descriptor.rasterSampleCount = samples;
    descriptor.colorAttachments[0].pixelFormat = color;
    descriptor.threadgroupSizeMatchesTileSize = YES;
    NSError* cause = nil;
    id<MTLRenderPipelineState> state = [compiler newRenderPipelineStateWithDescriptor:descriptor compilerTaskOptions:nil error:&cause];
    if (!state) setFail(error, name, cause);
    return state;
}

id<MTLBuffer> Gpu::newBuffer(size_t bytes, NSString* label) const {
    id<MTLBuffer> buffer = [device newBufferWithLength:std::max<size_t>(bytes, 16) options:MTLResourceStorageModeShared];
    buffer.label = label;
    return buffer;
}

id<MTL4ArgumentTable> Gpu::newArgumentTable() const {
    MTL4ArgumentTableDescriptor* descriptor = [MTL4ArgumentTableDescriptor new];
    descriptor.maxBufferBindCount = 4;
    descriptor.maxTextureBindCount = 8;
    descriptor.initializeBindings = YES;
    return [device newArgumentTableWithDescriptor:descriptor error:nil];
}

id<MTLResidencySet> Gpu::newResidencySet(NSString* label) const {
    MTLResidencySetDescriptor* descriptor = [MTLResidencySetDescriptor new];
    descriptor.label = label;
    return [device newResidencySetWithDescriptor:descriptor error:nil];
}

void Gpu::commit(id<MTL4CommandBuffer> commands, MTL4CommitOptions* options) {
    if (options) {
        [queue commit:&commands count:1 options:options];
    } else {
        [queue commit:&commands count:1];
    }
    [queue signalEvent:timeline value:++submitted];
}

bool Gpu::waitFor(uint64_t submission) const {
    return timeline.signaledValue >= submission || [timeline waitUntilSignaledValue:submission timeoutMS:10000];
}

bool Gpu::run(NSString* label, id<MTLResidencySet> residency, std::string& error,
              const std::function<void(id<MTL4CommandBuffer>, ConstantArena&)>& encode) {
    [loadAllocator_ reset];
    loadArena_->reset();
    if (![residency containsAllocation:loadArena_->buffer()]) [residency addAllocation:loadArena_->buffer()];
    [residency commit];

    id<MTL4CommandBuffer> commands = [device newCommandBuffer];
    commands.label = label;
    [commands beginCommandBufferWithAllocator:loadAllocator_];
    [commands useResidencySet:residency];
    encode(commands, *loadArena_);
    [commands endCommandBuffer];

    __block NSError* fault = nil;
    dispatch_semaphore_t finished = dispatch_semaphore_create(0);
    MTL4CommitOptions* options = [MTL4CommitOptions new];
    [options addFeedbackHandler:^(id<MTL4CommitFeedback> feedback) {
        fault = feedback.error;
        dispatch_semaphore_signal(finished);
    }];
    commit(commands, options);
    dispatch_semaphore_wait(finished, DISPATCH_TIME_FOREVER);
    if (fault) setFail(error, label, fault);
    return !fault;
}

void waitForEarlierWork(id<MTL4CommandEncoder> encoder, MTLStages stages) {
    [encoder barrierAfterQueueStages:MTLStageAll beforeStages:stages visibilityOptions:MTL4VisibilityOptionDevice];
}

}  // namespace bhop
