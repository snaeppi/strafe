#pragma once
// Renders single frames into CPU memory, for the shot tool and the tests.
#include <string>
#include <vector>

#include "bhop/renderer.h"
#include <simd/simd.h>

namespace bhop {

struct Image {
    uint32_t width = 0, height = 0;
    std::vector<simd_float4> pixels;  // linear Display P3, 1 is SDR white, top row first
    simd_float3 at(uint32_t x, uint32_t y) const { return pixels[size_t(y) * width + x].xyz; }
};

constexpr MTLPixelFormat kOffscreenFormat = MTLPixelFormatRGBA16Float;

struct Shot {
    View view;
    Ghost ghost;
    Overlay overlay;
    RenderSettings settings;
    bool adapt = false;  // let the exposure adjust to the view first, as it does in the game
};

id<MTLTexture> newOffscreenTarget(id<MTLDevice> device, uint32_t width, uint32_t height, MTLStorageMode storage);

// Returns an empty image and sets `error` if the GPU fails.
Image renderImage(Renderer& renderer, id<MTLDevice> device, uint32_t width, uint32_t height, const Shot& shot, std::string& error);

// 8-bit sRGB. Values above SDR white clip, as they would on an SDR display.
bool writePng(const Image& image, const std::string& path);

}  // namespace bhop
