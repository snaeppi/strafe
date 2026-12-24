#pragma once
// What a map author wants to know about a finished run.
#include "search.h"

namespace bhop::bot {

struct StageTime {
    uint32_t stage;
    float seconds;
};
struct PointPassed {
    size_t point;
    float seconds, speed;  // when the run was level with it. Seconds since the timer started.
    float distance;        // from the feet
};
// The first moment on the ground or on a ramp after a flight.
struct Touch {
    uint32_t tick;  // since the spawn
    float seconds;
    bool ramp;
    Vec3 feet;
    float speedBefore, speedAfter;  // horizontal on ground, total on ramps
    float flown;                    // horizontal distance since the last support
    // How much further the player could have come down in each direction and still have touched the
    // same surface, up to kFarMargin. On ramps left and right are up and down the face.
    float before, after, left, right;
    // The share of the flown distance that was needed. 1 means that it only just got there.
    float needed() const { return flown > 0 ? std::max(1 - before / flown, 0.0f) : 0; }
};
inline constexpr float kFarMargin = 400;

struct RunReport {
    bool finished = false;
    uint32_t ticks = 0;
    float seconds = 0, topSpeed = 0;
    uint32_t lastStage = 0;
    std::vector<StageTime> stages;
    std::vector<PointPassed> points;
    std::vector<Touch> touches;
};

// Plays the commands on a fresh Run.
RunReport examineRun(const Course& course, const std::vector<Command>& commands);

std::string describe(const RunReport& report, const Course& course, const std::vector<Node>& steps);

}  // namespace bhop::bot
