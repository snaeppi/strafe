#pragma once
// What the renderer can tell a developer tool beyond the public interface.
#include "bhop/renderer.h"

namespace bhop {

struct PassTimes {
    // Passes that wait for nothing before them overlap, and then count towards the earlier one.
    double wavesMs = 0, mirrorMs = 0, mainMs = 0, bloomMs = 0, postMs = 0;
};

struct Diagnostics {
    virtual ~Diagnostics() = default;
    // Off shows every place at the exposure the map asks for.
    virtual void setAdaptation(bool enabled) = 0;
    // Timestamps between passes keep the GPU from overlapping them, so measure totals without this.
    virtual void setPassTiming(bool enabled) = 0;
    // Of the newest frame that finished. Call after waitIdle().
    virtual PassTimes passTimes() const = 0;
};

}  // namespace bhop
