#include "shell/capture.h"

#import <ImageIO/ImageIO.h>
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>
#include <dlfcn.h>

#include <vector>

namespace strafe {
namespace {

bool write(CGImageRef image, const std::string& path) {
    if (!image) return false;
    NSURL* url = [NSURL fileURLWithPath:@(path.c_str())];
    CGImageDestinationRef file = CGImageDestinationCreateWithURL((__bridge CFURLRef)url, (__bridge CFStringRef)UTTypePNG.identifier, 1, nullptr);
    if (!file) return false;
    CGImageDestinationAddImage(file, image, nullptr);
    const bool ok = CGImageDestinationFinalize(file);
    CFRelease(file);
    return ok;
}

// Draws into 8 bits per channel, which converts the colours and clips highlights.
CGImageRef flatten(CGImageRef image, CGFloat scale) {
    const auto width = size_t(double(CGImageGetWidth(image)) * scale), height = size_t(double(CGImageGetHeight(image)) * scale);
    CGColorSpaceRef space = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
    CGContextRef context = CGBitmapContextCreate(nullptr, width, height, 8, 0, space, uint32_t(kCGImageAlphaNoneSkipLast) | uint32_t(kCGBitmapByteOrderDefault));
    CGColorSpaceRelease(space);
    CGContextSetInterpolationQuality(context, kCGInterpolationHigh);
    CGContextDrawImage(context, CGRectMake(0, 0, double(width), double(height)), image);
    CGImageRef flat = CGBitmapContextCreateImage(context);
    CGContextRelease(context);
    return flat;
}

}  // namespace

bool savePicture(id<MTLTexture> texture, const std::string& path, CGFloat scale) {
    const size_t row = texture.width * 8;
    NSMutableData* pixels = [NSMutableData dataWithLength:row * texture.height];
    [texture getBytes:pixels.mutableBytes bytesPerRow:row fromRegion:MTLRegionMake2D(0, 0, texture.width, texture.height) mipmapLevel:0];
    CGDataProviderRef provider = CGDataProviderCreateWithCFData((__bridge CFDataRef)pixels);
    CGColorSpaceRef space = CGColorSpaceCreateWithName(kCGColorSpaceExtendedLinearDisplayP3);
    const CGBitmapInfo info = uint32_t(kCGImageAlphaNoneSkipLast) | uint32_t(kCGBitmapFloatComponents) | uint32_t(kCGBitmapByteOrder16Little);
    CGImageRef image = CGImageCreate(texture.width, texture.height, 16, 64, row, space, info, provider, nullptr, false, kCGRenderingIntentDefault);
    CGColorSpaceRelease(space);
    CGDataProviderRelease(provider);
    if (!image) return false;
    CGImageRef flat = flatten(image, scale);
    CGImageRelease(image);
    const bool ok = write(flat, path);
    CGImageRelease(flat);
    return ok;
}

bool saveWindow(NSWindow* window, const std::string& path) {
    // An app may read its own windows without the screen recording permission, but only through this
    // function, which newer headers no longer declare.
    using Create = CGImageRef (*)(CGRect, uint32_t, uint32_t, uint32_t);
    const auto create = Create(dlsym(RTLD_DEFAULT, "CGWindowListCreateImage"));
    if (!create) return false;
    constexpr uint32_t kIncludingWindow = 1 << 3, kIgnoreFraming = 1 << 0, kBestResolution = 1 << 3;
    CGImageRef image = create(CGRectNull, kIncludingWindow, uint32_t(window.windowNumber), kIgnoreFraming | kBestResolution);
    if (!image) return false;
    CGImageRef flat = flatten(image, 1);
    CGImageRelease(image);
    const bool ok = write(flat, path);
    CGImageRelease(flat);
    return ok;
}

}  // namespace strafe
