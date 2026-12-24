#include "shell/displays.h"

#import <ColorSync/ColorSync.h>
#import <IOKit/graphics/IOGraphicsTypes.h>

#include <algorithm>
#include <cmath>

namespace strafe {
namespace {

CGDirectDisplayID idOf(NSScreen* screen) { return [screen.deviceDescription[@"NSScreenNumber"] unsignedIntValue]; }

DisplayMode describe(CGDisplayModeRef mode) {
    return {.points = {int(CGDisplayModeGetWidth(mode)), int(CGDisplayModeGetHeight(mode))},
            .pixels = {int(CGDisplayModeGetPixelWidth(mode)), int(CGDisplayModeGetPixelHeight(mode))},
            .rate = CGDisplayModeGetRefreshRate(mode)};
}

NSArray* modesOf(CGDirectDisplayID display) {
    NSDictionary* all = @{(__bridge NSString*)kCGDisplayShowDuplicateLowResolutionModes : @YES};
    return (__bridge_transfer NSArray*)CGDisplayCopyAllDisplayModes(display, (__bridge CFDictionaryRef)all);
}

std::string uuidOf(CGDirectDisplayID display) {
    CFUUIDRef uuid = CGDisplayCreateUUIDFromDisplayID(display);
    if (!uuid) return "";
    NSString* text = (__bridge_transfer NSString*)CFUUIDCreateString(nullptr, uuid);
    CFRelease(uuid);
    return text.UTF8String;
}

bool setMode(CGDirectDisplayID display, const DisplayMode& wanted) {
    for (id item in modesOf(display)) {
        CGDisplayModeRef mode = (__bridge CGDisplayModeRef)item;
        if (describe(mode) != wanted || !CGDisplayModeIsUsableForDesktopGUI(mode)) continue;
        CGDisplayConfigRef change;
        if (CGBeginDisplayConfiguration(&change) != kCGErrorSuccess) return false;
        CGConfigureDisplayWithDisplayMode(change, display, mode, nullptr);
        return CGCompleteDisplayConfiguration(change, kCGConfigureForAppOnly) == kCGErrorSuccess;
    }
    return false;
}

}  // namespace

DisplayInfo describe(NSScreen* screen) {
    DisplayInfo d;
    d.id = idOf(screen);
    d.uuid = uuidOf(d.id);
    d.name = screen.localizedName.UTF8String;
    d.hdr = screen.maximumPotentialExtendedDynamicRangeColorComponentValue > 1;
    if (CGDisplayModeRef mode = CGDisplayCopyDisplayMode(d.id)) {
        d.current = describe(mode);
        CGDisplayModeRelease(mode);
    }
    // In low power mode the display is slower than its modes say. Some displays do not state a rate.
    const auto most = double(std::max<NSInteger>(screen.maximumFramesPerSecond, 1));
    const bool limited = d.current.rate > most + 1;
    if (limited || d.current.rate <= 0) d.current.rate = most;
    PixelSize native;
    for (id item in modesOf(d.id)) {
        CGDisplayModeRef mode = (__bridge CGDisplayModeRef)item;
        const PixelSize pixels = describe(mode).pixels;
        if (CGDisplayModeGetIOFlags(mode) & kDisplayModeNativeFlag && pixels.height > native.height) native = pixels;
        if (CGDisplayModeIsUsableForDesktopGUI(mode) && !(limited && describe(mode).rate > most + 1)) d.modes.push_back(describe(mode));
    }
    d.panel.pixels = panelPixels(native, d.current.pixels, CGDisplayIsBuiltin(d.id));
    d.panel.notch = int(std::lround(screen.safeAreaInsets.top * d.panel.pixels.height / NSHeight(screen.frame)));
    return d;
}

std::vector<DisplayInfo> connectedDisplays() {
    std::vector<DisplayInfo> displays;
    for (NSScreen* screen in NSScreen.screens) displays.push_back(describe(screen));
    for (DisplayInfo& d : displays) {
        const auto same = [&](const DisplayInfo& other) { return other.name == d.name; };
        if (std::ranges::count_if(displays, same) < 2) continue;
        const std::string name = d.name;
        int number = 0;
        for (DisplayInfo& other : displays)
            if (other.name == name) other.name += " " + std::to_string(++number);
    }
    return displays;
}

NSScreen* screenOf(CGDirectDisplayID display) {
    for (NSScreen* screen in NSScreen.screens)
        if (idOf(screen) == display) return screen;
    return nil;
}

void RateSwitch::use(const DisplayInfo& display, const DisplayMode& mode) {
    if (display_ == display.id && used_ == mode) return;
    if (display_ != display.id) giveBack();
    const DisplayMode desktop = desktop_.value_or(display.current);
    display_ = display.id;
    used_ = mode;
    if (setMode(display_, mode)) desktop_ = desktop;
    if (desktop_ == mode) desktop_.reset();
}

void RateSwitch::giveBack() {
    if (desktop_ && screenOf(display_)) setMode(display_, *desktop_);
    display_ = 0;
    desktop_.reset();
}

}  // namespace strafe
