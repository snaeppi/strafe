#pragma once
// Draws one map. Objective-C++ only. All calls on one thread.
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>

#include <functional>
#include <memory>
#include <optional>
#include <span>
#include <string>

#include "bhop/math.h"

namespace bhop {

struct View {
    Vec3 eye;  // Source units
    float yaw = 0, pitch = 0, roll = 0;  // degrees, as in Command
    float fovY = 74;                     // vertical field of view, degrees
    double time = 0;                     // seconds, drives water and other animation
};

// A translucent figure standing at `origin` (feet), e.g. the personal-best ghost.
struct Ghost {
    Vec3 origin;
    float yaw = 0;
    float height = 62;
    float opacity = 0;  // 0 hides it
};

// HUD, drawn last in display space. Pixel coordinates, origin top left.
struct OverlayQuad {
    float rect[4];    // x, y, width, height
    float uv[4];      // u0, v0, u1, v1 into the atlas, ignored when textured == 0
    float color[4];   // display-linear, premultiplied. 1.0 is SDR white
    float cornerRadius = 0;
    uint32_t textured = 0;  // 1: multiply by atlas.r (coverage)
    uint32_t reserved[2] = {};
};
static_assert(sizeof(OverlayQuad) == 64);
struct Overlay {
    std::span<const OverlayQuad> quads;
    id<MTLTexture> atlas = nil;
};

struct FrameStats {
    double gpuMs = 0;  // GPU start to end of this frame
    uint32_t draws = 0;
    uint32_t triangles = 0;
    bool failed = false;  // the GPU reported an error and the frame is incomplete
};

// A picture of its own size on part of the target. The rest stays black.
struct Placement {
    uint32_t width = 0, height = 0;                     // as drawn, pixels
    uint32_t x = 0, y = 0, shownWidth = 0, shownHeight = 0;  // on the target
};

struct RenderSettings {
    float edrHeadroom = 1;     // display's current maximum, 1 = SDR
    float exposureStops = 0;   // player brightness setting
    bool bloom = true;
    // Without one the picture is drawn into the target pixel by pixel, which saves a pass. The HUD
    // always covers the whole target.
    std::optional<Placement> placement;
};

class Renderer {
public:
    // `output` is the format of the drawables or textures passed to draw().
    static std::unique_ptr<Renderer> create(id<MTLDevice> device, MTLPixelFormat output,
                                            std::string& error);
    virtual ~Renderer() = default;

    // Loads geometry, textures, lightmap and sky, then renders the sun shadow map and the
    // reflection probes. Replaces the current map. Leaves the current map alone on failure.
    virtual bool loadMap(const std::string& bmapPath, std::string& error) = 0;

    // Encodes and commits one frame. `drawable` may be nil for offscreen targets. `done` is called
    // on an arbitrary thread when the GPU finishes.
    virtual void draw(id<MTLTexture> target, id<CAMetalDrawable> drawable, const View& view,
                      const Ghost& ghost, const Overlay& overlay, const RenderSettings& settings,
                      std::function<void(const FrameStats&)> done) = 0;

    virtual void waitIdle() = 0;
};

}  // namespace bhop
