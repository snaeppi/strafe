#pragma once
// Opens the exposure in dark places the way eyes do. Bright places keep the map's own exposure.
#include <cstdint>

#include "bhop/math.h"

namespace bhop {

class Adaptation {
public:
    void setEnabled(bool enabled) { enabled_ = enabled; }
    // Call when a new map is shown. The next measurement then applies at once.
    void cut() { ++scene_; }
    // Notices teleports. Returns the scene number to pass to measured() with this frame's result.
    uint32_t beginFrame(Vec3 eye);
    // `brightness` is the average log2 luminance of a frame at the map's own exposure.
    void measured(float brightness, uint32_t scene, double time);
    float stops() const { return enabled_ ? stops_ : 0; }

private:
    bool enabled_ = true;
    float stops_ = 0;
    double time_ = 0;
    Vec3 eye_{};
    uint32_t scene_ = 1, measuredScene_ = 0;
};

}  // namespace bhop
