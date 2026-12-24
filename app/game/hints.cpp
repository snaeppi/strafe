#include "game/hints.h"

#include <cmath>

#include "game/units.h"

namespace strafe {
namespace {

constexpr float kSurfLearned = 4;       // seconds on ramps after which the surf hint is over
constexpr float kSurfHintLinger = 2.5f;  // keep it readable after leaving the ramp

}  // namespace

void HintGuide::advance() {
    step_ = Step(int(step_) + 1);
    stepTime_ = 0;
}

void HintGuide::tick(const Motion& from, const Motion& to, float dt) {
    if (finished_) return;
    stepTime_ += dt;

    if (to.surfing) surfTime_ += dt, surfShown_ = kSurfHintLinger;
    else surfShown_ = std::max(0.0f, surfShown_ - dt);

    const float turned = wrapDegrees(to.yaw - from.yaw);
    switch (step_) {
        case Step::Walk:
            if (to.grounded && !to.teleported) walked_ += bhop::length2D(to.origin - from.origin);
            if (walked_ > 300) advance();
            break;
        case Step::Hop:
            hops_ = to.jumped ? hops_ + 1 : (to.grounded && from.grounded && !to.landed ? 0 : hops_);
            if (hops_ >= 3) advance();
            break;
        case Step::Strafe:
            // Left strafe is side -1 and turning left is positive yaw.
            if (!to.grounded && to.forward == 0 && turned * float(to.side) < 0) airTurn_ += std::abs(turned);
            if (airTurn_ > 240) advance();
            break;
        case Step::BuildSpeed:
            if (to.speed() > 400) advance();
            break;
        case Step::Restart:
            if (stepTime_ > 7) advance();
            break;
        case Step::Done:
            if (surfTime_ > kSurfLearned && surfShown_ <= 0) finished_ = true;
            break;
    }
}

std::optional<HintGuide::Hint> HintGuide::current() const {
    if (finished_) return std::nullopt;
    if (surfShown_ > 0 && surfTime_ < kSurfLearned + kSurfHintLinger)
        return Hint{"Surf the ramp", "Hold the key that points into the ramp and look along it. Never press forward.",
                    {Action::Left, Action::Right}};
    switch (step_) {
        case Step::Walk:
            return Hint{"Move", "Walk around and look with the mouse.",
                        {Action::Forward, Action::Left, Action::Back, Action::Right}};
        case Step::Hop:
            return holdToHop_ ? Hint{"Hop", "Hold jump. You leave the ground the moment you land and keep your speed.", {Action::Jump}}
                              : Hint{"Hop", "Press jump just as you land. The mouse wheel makes the timing easier.", {Action::Jump}};
        case Step::Strafe:
            return Hint{"Strafe in the air",
                        "Let go of forward. Hold left while you turn left, then right while you turn right.",
                        {Action::Left, Action::Right}};
        case Step::BuildSpeed:
            return Hint{"Build speed", "Turn smoothly and switch sides on every hop. Reach 400.", {}};
        case Step::Restart:
            return Hint{"Start over any time", "Restart the run, or go back to the current stage.",
                        {Action::Restart, Action::RestartStage}};
        case Step::Done: return std::nullopt;
    }
    return std::nullopt;
}

}  // namespace strafe
