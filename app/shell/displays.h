#pragma once
// The connected displays, described as the rules in game/display.h need them.
#import <AppKit/AppKit.h>

#include <optional>
#include <string>
#include <vector>

#include "game/display.h"

namespace strafe {

struct DisplayInfo {
    CGDirectDisplayID id = 0;
    std::string uuid;  // stays the same when it is unplugged and plugged in again
    std::string name;
    PanelShape panel;
    std::vector<DisplayMode> modes;
    DisplayMode current;
    bool hdr = false;
};

DisplayInfo describe(NSScreen* screen);
std::vector<DisplayInfo> connectedDisplays();
NSScreen* screenOf(CGDirectDisplayID display);  // nil if it is gone

// Another refresh rate for a display, only while the game runs: macOS takes it back if the game crashes.
class RateSwitch {
public:
    void use(const DisplayInfo& display, const DisplayMode& mode);
    void giveBack();
    // The desktop's own rate, while the game uses another one.
    std::optional<double> desktopRate() const { return desktop_ ? std::optional(desktop_->rate) : std::nullopt; }
    // Other apps would notice.
    bool isSlower() const { return desktop_ && used_.rate < desktop_->rate; }

private:
    CGDirectDisplayID display_ = 0;
    DisplayMode used_;                    // also if macOS refused it, so that the game does not ask forever
    std::optional<DisplayMode> desktop_;  // the mode to give back
};

}  // namespace strafe
