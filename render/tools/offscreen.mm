#include "offscreen.h"

#include "diagnostics.h"

#import <ImageIO/ImageIO.h>
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>

#include <cmath>

namespace bhop {

id<MTLTexture> newOffscreenTarget(id<MTLDevice> device, uint32_t width, uint32_t height, MTLStorageMode storage) {
    MTLTextureDescriptor* descriptor = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:kOffscreenFormat width:width height:height mipmapped:NO];
    descriptor.usage = MTLTextureUsageRenderTarget;
    descriptor.storageMode = storage;
    id<MTLTexture> texture = [device newTextureWithDescriptor:descriptor];
    texture.label = @"offscreen target";
    return texture;
}

Image renderImage(Renderer& renderer, id<MTLDevice> device, uint32_t width, uint32_t height, const Shot& shot, std::string& error) {
    id<MTLTexture> target = newOffscreenTarget(device, width, height, MTLStorageModeShared);
    dynamic_cast<Diagnostics&>(renderer).setAdaptation(shot.adapt);
    if (shot.adapt) {
        // The first measurement comes back when its frame slot is used again, and applies at once.
        for (int i = 0; i < 4; ++i) renderer.draw(target, nil, shot.view, shot.ghost, shot.overlay, shot.settings, nullptr);
    }
    dispatch_semaphore_t finished = dispatch_semaphore_create(0);
    bool failed = false;
    renderer.draw(target, nil, shot.view, shot.ghost, shot.overlay, shot.settings, [&failed, finished](const FrameStats& stats) {
        failed = stats.failed;
        dispatch_semaphore_signal(finished);
    });
    dispatch_semaphore_wait(finished, DISPATCH_TIME_FOREVER);
    if (failed) {
        error = "the GPU reported an error";
        return {};
    }
    std::vector<simd_half4> raw(size_t(width) * height);
    [target getBytes:raw.data() bytesPerRow:width * sizeof(simd_half4) fromRegion:MTLRegionMake2D(0, 0, width, height) mipmapLevel:0];
    Image image{width, height, std::vector<simd_float4>(raw.size())};
    for (size_t i = 0; i < raw.size(); ++i) image.pixels[i] = simd_float(raw[i]);
    return image;
}

bool writePng(const Image& image, const std::string& path) {
    const simd_float3x3 srgbFromP3 = simd_matrix(simd_float3{1.2249401f, -0.0420569f, -0.0196376f},
                                                 simd_float3{-0.2249402f, 1.0420571f, -0.0786361f},
                                                 simd_float3{0.0f, 0.0f, 1.0982735f});
    const auto encode = [](float x) {
        x = std::clamp(x, 0.0f, 1.0f);
        return uint8_t(std::lround(255 * (x <= 0.0031308f ? 12.92f * x : 1.055f * std::pow(x, 1 / 2.4f) - 0.055f)));
    };
    std::vector<uint8_t> bytes(image.pixels.size() * 4, 255);
    for (size_t i = 0; i < image.pixels.size(); ++i) {
        const simd_float3 color = simd_mul(srgbFromP3, image.pixels[i].xyz);
        for (int c = 0; c < 3; ++c) bytes[i * 4 + size_t(c)] = encode(color[c]);
    }
    CGColorSpaceRef space = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
    CGContextRef context = CGBitmapContextCreate(bytes.data(), image.width, image.height, 8, size_t(image.width) * 4, space,
                                                 CGBitmapInfo(kCGImageAlphaNoneSkipLast));
    CGImageRef picture = CGBitmapContextCreateImage(context);
    NSURL* url = [NSURL fileURLWithPath:@(path.c_str())];
    CGImageDestinationRef destination = CGImageDestinationCreateWithURL((__bridge CFURLRef)url, (__bridge CFStringRef)UTTypePNG.identifier, 1, nullptr);
    bool written = false;
    if (destination) {
        CGImageDestinationAddImage(destination, picture, nullptr);
        written = CGImageDestinationFinalize(destination);
        CFRelease(destination);
    }
    CGImageRelease(picture);
    CGContextRelease(context);
    CGColorSpaceRelease(space);
    return written;
}

}  // namespace bhop
