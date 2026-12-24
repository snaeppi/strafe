#include "game/replay_player.h"

#include <algorithm>

namespace strafe {

ReplayPlayer::ReplayPlayer(std::shared_ptr<const Track> track) : track_(std::move(track)) {
    const bhop::MoveConfig config = bhop::preset(track_->preset);
    StrafeMeter meter;
    for (size_t i = 1; i < track_->motions.size(); ++i) {
        const Motion& to = track_->motions[i];
        meter.tick(track_->motions[i - 1], to, config);
        if (to.jumped || to.teleported) jumps_.push_back({i, meter.last()});
    }
    restart();
}

StrafeMeter::Jump ReplayPlayer::jump() const {
    const auto next = std::ranges::upper_bound(jumps_, size_t(position_), {}, &RatedJump::index);
    return next == jumps_.begin() ? StrafeMeter::Jump{} : std::prev(next)->jump;
}

double ReplayPlayer::begin() const { return std::max(0.0, double(track_->start) - 1.0 / track_->tick); }

ReplayPlayer::Range ReplayPlayer::advance(double seconds) {
    const size_t before = size_t(position_);
    if (playing()) position_ = std::min(position_ + seconds * speed() / track_->tick, length());
    return {before + 1, size_t(position_) + 1};
}

void ReplayPlayer::seek(double seconds) {
    position_ = std::clamp(position_ + seconds / track_->tick, begin(), length());
}

void ReplayPlayer::restart() {
    position_ = begin();
    playing_ = true;
}

void ReplayPlayer::toggle() {
    if (atEnd()) restart();
    else playing_ = !playing_;
}

void ReplayPlayer::changeSpeed(int steps) {
    speed_ = size_t(std::clamp(int(speed_) + steps, 0, int(kSpeeds.size()) - 1));
}

}  // namespace strafe
