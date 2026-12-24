#pragma once
// Saves pictures for screenshots and map thumbnails.
#import <AppKit/AppKit.h>
#import <Metal/Metal.h>

#include <string>

namespace strafe {

// `texture` holds extended linear Display P3 and is readable by the CPU. Brighter than white is cut off.
bool savePicture(id<MTLTexture> texture, const std::string& path, CGFloat scale = 1);

// The window as the window server composes it, menus included.
bool saveWindow(NSWindow* window, const std::string& path);

}  // namespace strafe
