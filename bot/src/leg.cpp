#include "leg.h"

namespace bhop::bot {

bool offCourse(const Course& course, const Node& node) {
    constexpr float kFarAside = 350, kFarBelow = 700;
    const Route& route = course.route();
    const Vec3 away = node.attempt.player.origin - route.at(node.along);
    return length2D(away) > kFarAside + route.radius(node.along) || away.z < -kFarBelow ||
           course.missedStage(node.attempt, node.along);
}

float ugliness(const Course& course, const Node& node, const TickEvents& events, float speedBefore,
               bool wasDucking) {
    const auto squared = [](float x) { return x * x; };
    const PlayerState& p = node.attempt.player;
    const View& view = node.driver.view();
    float perSecond = 0.03f * squared(view.rate / 300) + 0.02f * squared(view.accel / 5000) +
                      0.03f * squared(node.driver.lookingAside() / 25);
    const float radius = course.route().radius(node.along);
    const float away = length(p.origin - course.route().at(node.along));
    perSecond += 0.35f * std::clamp((away - radius) / 200, 0.0f, 1.0f);

    if (node.driver.ducking()) perSecond += 0.15f;

    float once = !wasDucking && node.driver.ducking() ? 0.15f : 0;
    // Bumping into walls and dropping hard onto ramps.
    bool bumped = false;
    for (uint32_t i = 0; i < events.contactCount; ++i) bumped |= events.contacts[i].normal.z < 0.7f;
    const float lost = (speedBefore - length2D(p.velocity)) / std::max(speedBefore, 200.0f);
    if (bumped && lost > 0.02f) once += 0.5f * lost;
    return perSecond * course.config().tick + once;
}

float edgeRisk(const Course& course, const PlayerState& p) {
    constexpr float kSafe = 20, kStep = 18;
    const float heading = headingOf(p.velocity) / 57.29578f;
    const Vec3 ahead{std::cos(heading), std::sin(heading), 0}, left{-ahead.y, ahead.x, 0};
    const auto groundAt = [&](Vec3 offset) {
        const Vec3 above = p.origin + offset + Vec3{0, 0, kStep};
        const Trace t = course.world().sweep(playerHull(p.duck), above, above - Vec3{0, 0, 2 * kStep});
        return t.hit() || t.startSolid;
    };
    const bool sides[] = {groundAt(-ahead * kSafe), groundAt(ahead * kSafe), groundAt(left * kSafe), groundAt(-left * kSafe)};
    float risk = 0;
    for (const bool ground : sides) risk += ground ? 0 : 0.06f;
    const bool onRidge = (!sides[0] && !sides[1]) || (!sides[2] && !sides[3]);
    return onRidge ? risk + 0.3f : risk;
}

float remainingCost(const Course& course, const Node& node) {
    constexpr float kGain = 60;       // u/s per second that a good player gains over a whole run
    constexpr float kHorizon = 3000;  // units ahead over which today's speed still matters
    constexpr float kFreeSwing = 20;  // degrees off the route that strafing explains
    const PlayerState& p = node.attempt.player;
    const Route& route = course.route();
    const float remaining = std::max(route.length() - node.along, 0.0f);
    float energy = dot(p.velocity, p.velocity);
    if (!p.onGround()) {
        const float height = std::clamp(p.origin.z - route.at(node.along).z, -300.0f, 150.0f);
        energy += 2 * course.config().gravity * height;
    }
    const float off = std::abs(angleBetween(headingOf(route.direction(node.along)), headingOf(p.velocity)));
    const float aligned = std::cos(std::clamp(off - kFreeSwing, 0.0f, 80.0f) * 0.01745f);
    const float speed = std::sqrt(std::max(energy, 2500.0f)) * aligned;
    const auto timeFor = [&](float distance) {
        return (std::sqrt(speed * speed + 2 * kGain * distance) - speed) / kGain;
    };
    // Beyond the horizon every run is taken to go at the same pace.
    return timeFor(std::min(remaining, kHorizon)) + std::max(remaining - kHorizon, 0.0f) / 500;
}

}  // namespace bhop::bot
