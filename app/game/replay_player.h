#pragma once
#include <array>
#include <memory>
#include <vector>

#include "game/motion.h"
#include "game/strafe_meter.h"

namespace strafe {

// Playback position in a track, with pause, speed and seeking.
class ReplayPlayer {
public:
    enum class View : uint8_t { FirstPerson, Chase, Free };

    static constexpr std::array<float, 6> kSpeeds = {0.125f, 0.25f, 0.5f, 1, 2, 4};

    explicit ReplayPlayer(std::shared_ptr<const Track> track);

    // Moves on by `seconds` of real time. Returns the ticks passed over, as a range of indices.
    struct Range {
        size_t begin, end;
    };
    Range advance(double seconds);

    void seek(double seconds);  // relative
    void restart();
    void toggle();
    void changeSpeed(int steps);
    void nextView() { view_ = View((int(view_) + 1) % 3); }

    const Track& track() const { return *track_; }
    const Motion& from() const { return track_->at(size_t(position_)); }
    const Motion& to() const { return track_->at(size_t(position_) + 1); }
    float alpha() const { return float(position_ - double(size_t(position_))); }
    double position() const { return position_; }
    double length() const { return double(track_->motions.size() - 1); }
    bool atEnd() const { return position_ >= length(); }
    bool playing() const { return playing_ && !atEnd(); }
    float speed() const { return kSpeeds[speed_]; }
    View view() const { return view_; }
    StrafeMeter::Jump jump() const;  // the last finished jump at this position

private:
    double begin() const;  // a moment before the timer starts

    struct RatedJump {
        size_t index;  // of the motion in which it ended
        StrafeMeter::Jump jump;
    };

    std::shared_ptr<const Track> track_;
    std::vector<RatedJump> jumps_;  // rated once, so that seeking backwards needs no replaying
    double position_ = 0;  // in ticks
    size_t speed_ = 3;
    View view_ = View::FirstPerson;
    bool playing_ = true;
};

}  // namespace strafe
