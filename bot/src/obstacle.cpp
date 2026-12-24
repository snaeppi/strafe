#include "obstacle.h"

#include <algorithm>
#include <cstdarg>
#include <cstdio>
#include <numbers>

#include "leg.h"
#include "plans.h"

namespace bhop::bot {
namespace {

constexpr float kStandableNormalZ = 0.7f;
constexpr Aabb kFeet = {{-16, -16, 0}, {16, 16, 45}};

// The thing a route point stands on.
struct Target {
    Vec3 position;  // feet
    bool isRamp = false;
    uint32_t brush = kNoBrush;
};

Target targetAt(const World& world, Vec3 point) {
    for (const float above : {60.0f, 20.0f, 4.0f}) {
        const Trace t = world.sweep(kFeet, point + Vec3{0, 0, above}, point - Vec3{0, 0, 400});
        if (t.startSolid) continue;
        if (!t.hit()) break;
        return {.position = t.end, .isRamp = t.normal.z < kStandableNormalZ, .brush = t.brush};
    }
    return {.position = point};
}

constexpr float kMissed = 2;  // units below the target from which a player can no longer land on it

// Horizontal distance from a player who has just missed the target to the solid in its direction.
// Nothing if that is one of the solids they should have left behind.
std::optional<float> gapTo(const World& world, Vec3 feet, Vec3 target, std::span<const uint32_t> passed) {
    const Vec3 from{feet.x, feet.y, target.z - kMissed};
    const Vec3 toTarget = target - from;
    const float range = length2D(toTarget);
    if (range < 1) return 0;
    float nearest = range;
    for (const float turn : {-60.0f, -30.0f, 0.0f, 30.0f, 60.0f}) {
        const float heading = (headingOf(toTarget) + turn) * std::numbers::pi_v<float> / 180;
        const Trace t = world.sweep(kFeet, from, from + Vec3{std::cos(heading), std::sin(heading), 0} * range);
        if (std::ranges::find(passed, t.brush) != passed.end()) return std::nullopt;
        if (t.startSolid) return 0;
        if (t.hit()) nearest = std::min(nearest, t.fraction * range);
    }
    return nearest;
}

struct Try {
    bool crossed = false;
    std::optional<uint32_t> missedStage;  // passed the checkpoint of this stage without touching it
    float tooShort = 1e9f, tooLow = 1e9f;
    Vec3 nearest, from;

    bool betterThan(const Try& other) const {
        if (crossed != other.crossed) return crossed;
        return crossed ? tooShort < other.tooShort : tooLow < other.tooLow;
    }
};

// Plays a plan on until the player stands or surfs again or is lost, and measures the closest pass.
Try measure(const Course& course, const Node& from, const Plan& plan, const Target& target,
            std::span<const uint32_t> passed) {
    const float gravity = course.config().gravity, height = target.position.z - kMissed;
    Try result;
    result.from = from.attempt.player.origin;
    Node node = from;
    Vec3 before = node.attempt.player.origin;
    float highest = -1e9f;
    const auto watch = [&](const Command&, const TickEvents&, const Node& n) {
        const PlayerState& p = n.attempt.player;
        const Vec3 now = p.origin;
        const bool falls = before.z > height && now.z <= height;
        before = now;
        if (p.onGround() || n.driver.onRamp()) {
            result.from = now;
            highest = -1e9f;
            return;
        }
        if (result.crossed || (!falls && now.z <= highest)) return;
        const std::optional<float> gap = gapTo(course.world(), now, target.position, passed);
        if (!gap) return;
        highest = now.z;
        result.nearest = now;
        result.crossed = falls;
        result.tooShort = *gap;
        const float time = *gap / std::max(length2D(p.velocity), 1.0f);
        result.tooLow = target.position.z - now.z +
                        (falls ? -p.velocity.z * time + gravity * time * time / 2 : 0);
    };
    constexpr int kLegs = 4;  // a long flight is several legs
    for (int i = 0; i < kLegs && !result.crossed; ++i)
        if (playLeg(course, node, plan, {}, watch) != LegEnd::Alive || node.supported()) break;
    result.missedStage = course.missedStage(node.attempt, node.along);
    return result;
}

// Whether the player stands or surfs about where the route goes, and not on the floor of a pit.
bool onRoute(const Course& course, const Node& node) {
    if (!node.supported()) return false;
    const Route& route = course.route();
    size_t next = 1;
    while (next + 1 < route.points().size() && route.alongOf(next) < node.along) ++next;
    const float lower = std::min(route.points()[next - 1].position.z, route.points()[next].position.z);
    return node.attempt.player.origin.z > lower - (node.driver.onRamp() ? 300.0f : 64.0f);
}

std::string format(const char* pattern, ...) {
    char text[600];
    va_list values;
    va_start(values, pattern);
    std::vsnprintf(text, sizeof text, pattern, values);
    va_end(values);
    return text;
}

}  // namespace

Obstacle examineObstacle(const Course& course, const Options& options, const std::vector<Node>& reached) {
    const Route& route = course.route();
    std::vector<Node> takeoffs;
    float furthest = 0;
    for (const Node& node : reached)
        if (onRoute(course, node)) {
            takeoffs.push_back(node);
            furthest = std::max(furthest, node.along);
        }

    constexpr float kArrived = 48;  // units before a point that count as being there
    Obstacle o{};
    while (o.lastPoint + 1 < route.points().size() && route.alongOf(o.lastPoint + 1) <= furthest + kArrived)
        ++o.lastPoint;
    o.point = std::min(o.lastPoint + 1, route.points().size() - 1);
    const Target target = targetAt(course.world(), route.points()[o.point].position);
    std::vector<uint32_t> passed;
    for (size_t i = 0; i <= o.lastPoint; ++i) {
        const uint32_t brush = targetAt(course.world(), route.points()[i].position).brush;
        if (brush != kNoBrush && brush != target.brush) passed.push_back(brush);
    }
    o.targetHeight = target.position.z;
    o.targetIsRamp = target.isRamp;

    constexpr float kRunUp = 400;
    std::erase_if(takeoffs, [&](const Node& n) { return n.along < furthest - kRunUp; });
    if (takeoffs.empty()) return o;
    const auto speedOf = [](const Node& n) { return length2D(n.attempt.player.velocity); };
    std::ranges::stable_sort(takeoffs, std::greater{}, speedOf);
    o.bestSpeed = speedOf(takeoffs.front());

    // The fastest starts, and an even selection of the others.
    constexpr size_t kStarts = 60;
    constexpr int kPlansPerStart = 100, kRefinements = 2000;
    Random random(options.seed);
    const Node* bestStart = nullptr;
    Plan bestPlan;
    Try best;  // stays as it is if no try got past the last point
    const auto attempt = [&](const Node& start, const Plan& plan) {
        const Try t = measure(course, start, plan, target, passed);
        if (t.missedStage) o.missedStage = t.missedStage;
        if (!t.betterThan(best)) return;
        best = t;
        bestStart = &start;
        bestPlan = plan;
    };
    const size_t stride = std::max<size_t>(1, takeoffs.size() / kStarts);
    for (size_t i = 0; i < takeoffs.size(); i += i < kStarts ? 1 : stride)
        for (int k = 0; k < kPlansPerStart; ++k)
            attempt(takeoffs[i], drawPlan(course, takeoffs[i].attempt.player, takeoffs[i].along, options.skill, random));
    for (int k = 0; bestStart && k < kRefinements; ++k)
        attempt(*bestStart, varyPlan(bestPlan, random.inLog(0.05f, 1.0f), options.skill, random));

    o.from = best.from;
    o.crossed = best.crossed;
    o.tooShort = best.tooShort;
    o.tooLow = best.tooLow;
    o.nearest = best.nearest;
    return o;
}

std::string describe(const Obstacle& o, const Course& course) {
    const Route& route = course.route();
    const Vec3 last = route.points()[o.lastPoint].position, next = route.points()[o.point].position;
    std::string text = format(
        "no run found. Stuck before route point %zu of %zu at (%.0f, %.0f, %.0f), %.0f units along the route.\n"
        "  Last point reached: %zu at (%.0f, %.0f, %.0f). Best speed there: %.0f u/s.\n",
        o.point + 1, route.points().size(), double(next.x), double(next.y), double(next.z),
        double(route.alongOf(o.point)), o.lastPoint + 1, double(last.x), double(last.y), double(last.z),
        double(o.bestSpeed));
    const std::string missed =
        o.missedStage ? format("  Tries that went on from there did not touch the checkpoint of stage %u.\n", *o.missedStage) : "";
    if (o.point == o.lastPoint)
        return text + "  Every route point was reached, but none of the tries touched the finish volume.\n" + missed;
    const char* target = o.targetIsRamp ? "ramp" : "platform";
    text += format("  Nearest try: left the last support at (%.0f, %.0f, %.0f). ", double(o.from.x),
                   double(o.from.y), double(o.from.z));
    if (o.tooShort < 1 && (o.crossed || o.tooLow <= 0))
        text += format("It got to the %s at height %.0f, but every way on from there failed.\n", target,
                       double(o.targetHeight));
    else if (!o.crossed)
        text += format("Its feet rose to %.0f at (%.0f, %.0f): %.0f units too low for the %s at height %.0f, "
                       "which was %.0f units away.\n",
                       double(o.nearest.z), double(o.nearest.x), double(o.nearest.y), double(o.tooLow), target,
                       double(o.targetHeight), double(o.tooShort));
    else
        text += format("It fell through the height of the %s, %.0f, at (%.0f, %.0f): %.0f units too short. "
                       "At the edge it would have been %.0f units too low.\n",
                       target, double(o.targetHeight), double(o.nearest.x), double(o.nearest.y),
                       double(o.tooShort), double(o.tooLow));
    return text + missed;
}

}  // namespace bhop::bot
