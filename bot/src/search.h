#pragma once
// Finds a run through a course.
//
// The search keeps a collection of situations a player can really reach, sorted by how far along
// the route they are. It works through them from start to finish, again and again. From each chosen
// situation it plays many different plans through the real movement code, each up to the next
// landing, ramp or decision, and adds what survives. Of similar situations only the best is kept, so
// slow, fast, high, low, left and right ones all stay available when a later obstacle needs them.
#include <functional>
#include <span>
#include <unordered_map>

#include "driver.h"

namespace bhop::bot {

struct Options {
    Skill skill = cleanSkill();
    uint64_t seed = 1;
    int threads = 6;
    // How long to search, as seconds of work for six threads on an M4 Pro. Converted to a number of
    // simulated ticks, so the result depends neither on the load of the machine nor on `threads`.
    float seconds = 60;
    std::function<void(const std::string&)> log;  // progress for a person, may be empty
};

// A situation in which a plan has ended and the next one starts.
struct Node {
    Attempt attempt;
    Driver driver;
    float along = 0;     // position on the route
    uint32_t ticks = 0;  // since the spawn
    float cost = 0;      // seconds, plus what looks bad
    float value = 0;     // cost plus the expected cost of the rest. Lower is better.
    Plan plan;           // what led here from the parent
    Slip slip;
    int32_t parent = -1;
    float share = 1;     // of the tries at this plan that worked, below 1 only for a skill with mistakes

    bool supported() const { return attempt.player.onGround() || driver.onRamp(); }
};

// Why no run was found.
struct Obstacle {
    size_t point;         // the first route point that no try got to
    size_t lastPoint;     // the last one that was reached
    Vec3 from;            // where the best tries left the last thing they stood or surfed on
    float bestSpeed;      // the highest speed reached there, horizontal
    bool crossed = false;  // whether a try came down through the height of the target
    float tooShort = 0;   // horizontal distance from the feet box to the target at its height
    float tooLow = 0;     // how far below the target the feet were at its edge
    Vec3 nearest;         // feet of the nearest try
    float targetHeight = 0;
    bool targetIsRamp = false;
    std::optional<uint32_t> missedStage;  // tries that got further missed the checkpoint of this stage
};

struct Solution {
    std::vector<Command> commands;  // empty if no run was found
    std::vector<Node> steps;        // from the spawn to the finish
    std::optional<Obstacle> obstacle;
    uint64_t simulatedTicks = 0;
    double wallSeconds = 0;
};

Solution solve(const Course& course, const Options& options);

}  // namespace bhop::bot
