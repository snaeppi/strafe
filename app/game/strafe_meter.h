#pragma once
#include "bhop/movement.h"
#include "game/motion.h"

namespace strafe {

// Rates the air strafing of each jump the way bhop servers do.
class StrafeMeter {
public:
    struct Jump {
        float speed = 0;     // at take-off
        bool rated = false;  // false for a jump from a run, with no strafing before it
        float gain = 0;      // 0..1, share of the speed that perfect strafing would have added
        float sync = 0;      // 0..1, share of turning ticks in which speed went up
    };

    void tick(const Motion& from, const Motion& to, const bhop::MoveConfig& config);
    void reset() { *this = {}; }

    // The last finished jump. Speed 0 means there is none yet.
    const Jump& last() const { return last_; }
    float gain() const { return strafeTicks_ ? gainSum_ / float(strafeTicks_) : 0; }
    float sync() const { return turnTicks_ ? float(syncTicks_) / float(turnTicks_) : 0; }

private:
    void beginFlight();

    Jump last_;
    float gainSum_ = 0;
    float groundSeconds_ = 0;
    int strafeTicks_ = 0, turnTicks_ = 0, syncTicks_ = 0;
};

}  // namespace strafe
