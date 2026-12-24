#pragma once
// One leg of a run: a plan played through the real movement code until the next decision.
#include "search.h"

namespace bhop::bot {

enum class LegEnd { Failed, Alive, Finished };

inline constexpr float kLongestFlight = 1.3f;  // seconds without support before a new decision
inline constexpr float kLongestLeg = 4;        // seconds, longer means stuck

// Too far from the route, or past a checkpoint without touching it.
bool offCourse(const Course& course, const Node& node);
// What one tick costs beyond its time because of how it looks, in seconds.
float ugliness(const Course& course, const Node& node, const TickEvents& events, float speedBefore,
               bool wasDucking);
// What a landing near an edge costs. A clean run comes down well inside a platform.
float edgeRisk(const Course& course, const PlayerState& player);
// Expected cost from the node to the finish.
float remainingCost(const Course& course, const Node& node);

// Plays `plan` from `node`, which becomes the situation at the end of the leg. Calls
// onTick(command, events, node) after every tick.
template <class OnTick>
LegEnd playLeg(const Course& course, Node& node, const Plan& plan, const Slip& slip, OnTick&& onTick) {
    const float dt = course.config().tick;
    node.plan = plan;
    node.slip = slip;
    node.driver.begin(plan, slip);
    float time = 0, unsupported = 0;
    while (time < kLongestLeg) {
        const bool wasOnGround = node.attempt.player.onGround(), wasOnRamp = node.driver.onRamp();
        const float speedBefore = length2D(node.attempt.player.velocity);
        const bool wasDucking = node.driver.ducking();
        const Command cmd = node.driver.drive(course, node.attempt, node.along);
        const TickEvents events = course.tick(node.attempt, cmd);
        node.driver.observe(course, node.attempt, events);
        node.along = course.route().follow(node.along, node.attempt.player.origin);
        ++node.ticks;
        time += dt;
        node.cost += dt + ugliness(course, node, events, speedBefore, wasDucking);
        onTick(cmd, events, node);

        if (node.attempt.failed || offCourse(course, node)) return LegEnd::Failed;
        if (node.attempt.phase == RunPhase::Finished) return LegEnd::Finished;
        const bool onGround = node.attempt.player.onGround(), onRamp = node.driver.onRamp();
        unsupported = onGround || onRamp ? 0 : unsupported + dt;
        const bool arrived = (onGround && !wasOnGround) || (onRamp && !wasOnRamp && !onGround);
        const bool ranEnough = onGround && !plan.jump && time >= plan.runTime;
        const bool rodeEnough = onRamp && node.driver.timeOnRamp() >= plan.rampTime;
        if (onGround && !wasOnGround) node.cost += edgeRisk(course, node.attempt.player);
        if (arrived || ranEnough || rodeEnough || unsupported >= kLongestFlight) return LegEnd::Alive;
    }
    return LegEnd::Failed;
}

}  // namespace bhop::bot
