#include "game/strafe_meter.h"

#include <cmath>
#include <numbers>

#include "game/units.h"

namespace strafe {
namespace {

constexpr float kChainEnds = 0.15f;  // seconds on the ground after which the next jump starts afresh

}  // namespace

void StrafeMeter::beginFlight() {
    gainSum_ = 0;
    strafeTicks_ = turnTicks_ = syncTicks_ = 0;
}

void StrafeMeter::tick(const Motion& from, const Motion& to, const bhop::MoveConfig& config) {
    if (to.teleported) return reset();
    if (to.jumped) {
        last_ = {to.speed(), strafeTicks_ > 0, gain(), sync()};
        groundSeconds_ = 0;
        return beginFlight();
    }
    groundSeconds_ = to.grounded ? groundSeconds_ + config.tick : 0;
    if (groundSeconds_ > kChainEnds) beginFlight();
    if (from.grounded || to.surfing || (to.forward == 0 && to.side == 0)) return;

    const float yaw = to.yaw * std::numbers::pi_v<float> / 180;
    const bhop::Vec3 ahead{std::cos(yaw), std::sin(yaw), 0}, right{ahead.y, -ahead.x, 0};
    const bhop::Vec3 wish = bhop::normalize(ahead * float(to.forward) + right * float(to.side));
    const float along = bhop::dot(from.velocity, wish);
    ++strafeTicks_;
    if (along < config.airSpeedCap) gainSum_ += std::max(0.0f, 1 - std::abs(along) / config.airSpeedCap);
    if (std::abs(wrapDegrees(to.yaw - from.yaw)) > 0.001f) {
        ++turnTicks_;
        if (to.speed() > from.speed()) ++syncTicks_;
    }
}

}  // namespace strafe
