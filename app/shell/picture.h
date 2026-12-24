#pragma once
// From the game's picture to the renderer's arguments.
#include <algorithm>

#include "bhop/renderer.h"
#include "game/game.h"
#include "game/units.h"

namespace strafe {

inline bhop::View viewOf(const GamePicture& p, const Settings& s, double time) {
    return {.eye = p.eye, .yaw = p.yaw, .pitch = p.pitch, .roll = 0, .fovY = verticalFov(s[Setting::FieldOfView]), .time = time};
}

inline bhop::Ghost figureOf(const GamePicture& p) {
    return {.origin = p.figure.origin, .yaw = p.figure.yaw, .height = p.figure.height, .opacity = p.figure.opacity};
}

inline bhop::RenderSettings renderSettings(const Settings& s, float headroom, const Drawable& d) {
    bhop::RenderSettings r{.edrHeadroom = s.on(Setting::Hdr) ? std::max(headroom, 1.0f) : 1, .exposureStops = s[Setting::Brightness],
                           .bloom = s.on(Setting::Bloom), .placement = {}};
    const PictureLayout& p = d.picture;
    if (!d.direct())
        r.placement = {.width = uint32_t(p.size.width), .height = uint32_t(p.size.height), .x = uint32_t(p.x), .y = uint32_t(p.y),
                       .shownWidth = uint32_t(p.shown.width), .shownHeight = uint32_t(p.shown.height)};
    return r;
}

}  // namespace strafe
