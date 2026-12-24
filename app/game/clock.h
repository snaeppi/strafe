#pragma once
#include <algorithm>
#include <cmath>

namespace strafe {

// Turns frame times into fixed simulation ticks. All times are in seconds on one clock.
class TickClock {
public:
    explicit TickClock(double tick) : tick_(tick) {}

    // Starts, or continues after a pause: the first tick is due one tick after `now`.
    void resume(double now) { next_ = now + tick_; }

    // Returns how many ticks are due. After a stall longer than kMaxCatchUp the lost time is
    // dropped, so the game slows down once and never has to chase the clock.
    int advance(double now) {
        if (now - next_ > kMaxCatchUp) next_ = now - kMaxCatchUp;
        if (now < next_) {
            first_ = next_;
            alpha_ = std::clamp(1 - (next_ - now) / tick_, 0.0, 1.0);
            return 0;
        }
        const int due = int(std::floor((now - next_) / tick_)) + 1;
        first_ = next_;
        next_ += due * tick_;
        alpha_ = std::clamp(1 - (next_ - now) / tick_, 0.0, 1.0);
        return due;
    }

    // Time at which tick i of the last advance() is due. Input up to then belongs to it.
    double tickTime(int i) const { return first_ + i * tick_; }

    // Position of the frame between the last two ticks: 0 shows the older, 1 the newer.
    float alpha() const { return float(alpha_); }

    double tick() const { return tick_; }

    static constexpr double kMaxCatchUp = 0.1;

private:
    double tick_;
    double next_ = 0;
    double first_ = 0;
    double alpha_ = 0;
};

}  // namespace strafe
