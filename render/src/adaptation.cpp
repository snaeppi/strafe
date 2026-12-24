#include "adaptation.h"

#include <algorithm>
#include <cmath>

namespace bhop {
namespace {

constexpr float kComfortable = -3.5f;  // log2 luminance from which up nothing changes
constexpr float kStrength = 0.55f;     // share of the difference that is made up for
constexpr float kMostStops = 2.5f;
constexpr float kOpenSeconds = 0.7f, kCloseSeconds = 0.25f;
constexpr float kTeleport = 512;  // units per frame

}  // namespace

uint32_t Adaptation::beginFrame(Vec3 eye) {
    const Vec3 step = eye - eye_;
    if (dot(step, step) > kTeleport * kTeleport) cut();
    eye_ = eye;
    return scene_;
}

void Adaptation::measured(float brightness, uint32_t scene, double time) {
    if (!std::isfinite(brightness)) return;
    const float target = std::clamp((kComfortable - brightness) * kStrength, 0.0f, kMostStops);
    const float elapsed = std::clamp(float(time - time_), 0.0f, 0.1f);
    time_ = time;
    if (scene != measuredScene_) {
        measuredScene_ = scene;
        stops_ = target;
        return;
    }
    stops_ += (target - stops_) * (1 - std::exp(-elapsed / (target > stops_ ? kOpenSeconds : kCloseSeconds)));
}

}  // namespace bhop
