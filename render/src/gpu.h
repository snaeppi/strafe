#pragma once
// Metal 4 device objects and the few operations everything else in the renderer is built from.
#import <Metal/Metal.h>

#include <functional>
#include <memory>
#include <string>

#include "../shaders/shared.h"

namespace bhop {

// Memory for constants that live until the GPU has read them. Reset when that is certain.
class ConstantArena {
public:
    ConstantArena(id<MTLDevice> device, size_t capacity);
    template <typename T>
    MTLGPUAddress push(const T& value) { return pushBytes(&value, sizeof(T)); }
    MTLGPUAddress pushBytes(const void* bytes, size_t size);
    void reset() { used_ = 0; }
    id<MTLBuffer> buffer() const { return buffer_; }

private:
    id<MTLBuffer> buffer_;
    size_t used_ = 0;
};

struct RenderPipelineInfo {
    NSString* vertex;
    NSString* fragment;
    MTLPixelFormat color = MTLPixelFormatInvalid;
    enum class Blend { None, Premultiplied, DualSource, Water, DepthOnly } blend = Blend::None;
    uint32_t samples = 1;
    enum class For { Eye, Probe, Mirror } view = For::Eye;  // sets the kCapture and kMirror function constants
};

struct Gpu {
    id<MTLDevice> device;
    id<MTL4CommandQueue> queue;
    id<MTL4Compiler> compiler;
    id<MTLLibrary> library;
    id<MTLSharedEvent> timeline;  // signalled with `submitted` after each commit
    uint64_t submitted = 0;

    static std::unique_ptr<Gpu> create(id<MTLDevice> device, std::string& error);

    // Pipeline functions return nil and set `error` on failure.
    id<MTLComputePipelineState> computePipeline(NSString* function, std::string& error) const;
    id<MTLRenderPipelineState> renderPipeline(const RenderPipelineInfo& info, std::string& error) const;
    id<MTLRenderPipelineState> tilePipeline(NSString* function, MTLPixelFormat color, uint32_t samples,
                                            std::string& error) const;

    id<MTLBuffer> newBuffer(size_t bytes, NSString* label) const;
    id<MTL4ArgumentTable> newArgumentTable() const;
    id<MTLResidencySet> newResidencySet(NSString* label) const;

    void commit(id<MTL4CommandBuffer> commands, MTL4CommitOptions* options = nil);
    // False if the GPU did not get there within ten seconds.
    bool waitFor(uint64_t submission) const;

    // Encodes, submits and waits. Returns false and sets `error` if the GPU reports a fault.
    bool run(NSString* label, id<MTLResidencySet> residency, std::string& error,
             const std::function<void(id<MTL4CommandBuffer>, ConstantArena&)>& encode);

private:
    id<MTL4CommandAllocator> loadAllocator_;
    std::unique_ptr<ConstantArena> loadArena_;
};

// Makes everything written by earlier work on the queue visible to `stages` of this encoder.
void waitForEarlierWork(id<MTL4CommandEncoder> encoder, MTLStages stages);

void setFail(std::string& error, NSString* what, NSError* cause);

}  // namespace bhop
