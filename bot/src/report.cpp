#include "report.h"

#include <cstdio>

namespace bhop::bot {
namespace {

constexpr float kStandableNormalZ = 0.7f;
constexpr float kDemanding = 0.85f;  // docs/maps.md

// How far the surface under the player goes on in a direction. Follows gentle bends.
float extent(const World& world, const PlayerState& p, Vec3 direction, Vec3 normal) {
    constexpr float kStep = 4, kClear = 3, kReach = 8;
    const Aabb hull = playerHull(p.duck);
    Vec3 at = p.origin;
    for (float d = kStep; d <= kFarMargin; d += kStep) {
        const Vec3 above = at + direction * kStep + normal * kClear;
        const Trace t = world.sweep(hull, above, above - normal * kReach);
        if (!t.hit() || t.startSolid || dot(t.normal, normal) < 0.9f) return d - kStep;
        at = t.end;
        normal = t.normal;
    }
    return kFarMargin;
}

void addMargins(Touch& touch, const World& world, const PlayerState& p, Vec3 normal, Vec3 travel) {
    // Directions in the surface: the travel, and to its left or up the face.
    Vec3 along = normalize(travel - normal * dot(travel, normal));
    if (along == Vec3{}) along = {1, 0, 0};
    Vec3 aside = cross(normal, along);
    if (touch.ramp) {
        aside = normalize(Vec3{0, 0, 1} - normal * normal.z);
        along = normalize(along - aside * dot(along, aside));
    }
    touch.before = extent(world, p, -along, normal);
    touch.after = extent(world, p, along, normal);
    touch.left = extent(world, p, aside, normal);
    touch.right = extent(world, p, -aside, normal);
}

void append(std::string& text, const char* pattern, auto... values) {
    char line[400];
    std::snprintf(line, sizeof line, pattern, values...);
    text += line;
}

}  // namespace

RunReport examineRun(const Course& course, const std::vector<Command>& commands) {
    const Route& route = course.route();
    const float dt = course.config().tick;
    constexpr float kNewTouch = 0.1f;  // seconds in the air that make the next contact a new one
    RunReport r;
    Run run(course.world(), course.config());
    float along = route.follow(0, run.player().origin), stageStart = 0, inAir = 0;
    size_t nextPoint = 0;
    uint32_t stage = 0;
    Vec3 lastSupport = run.player().origin;
    for (uint32_t tick = 1; tick <= commands.size() && run.phase() != RunPhase::Finished; ++tick) {
        const Vec3 velocity = run.player().velocity;
        const RunEvents events = run.tick(commands[tick - 1]);
        const PlayerState& p = run.player();
        const float now = float(run.ticks()) * dt, speed = length2D(p.velocity);
        r.topSpeed = std::max(r.topSpeed, speed);
        if (events.checkpoint || events.finished) {
            r.stages.push_back({stage, now - stageStart});
            stageStart = now;
            stage = run.stage();
        }

        along = route.follow(along, p.origin);
        for (; nextPoint < route.points().size() && along >= route.alongOf(nextPoint) - 1; ++nextPoint)
            r.points.push_back({nextPoint, now, speed, length(p.origin - route.points()[nextPoint].position)});

        Vec3 normal;
        if (p.onGround()) {
            normal = course.world().sweep(playerHull(p.duck), p.origin, p.origin - Vec3{0, 0, 4}).normal;
            if (normal.z < kStandableNormalZ) normal = {0, 0, 1};  // only a corner of the box stands
        }
        for (uint32_t i = 0; i < events.move.contactCount && !p.onGround(); ++i)
            if (const Vec3 n = events.move.contacts[i].normal; n.z > 0.1f && n.z < kStandableNormalZ) normal = n;
        inAir += dt;
        if (normal == Vec3{}) continue;
        if (inAir > kNewTouch) {
            Touch t{};
            t.tick = tick;
            t.seconds = now;
            t.ramp = !p.onGround();
            t.feet = p.origin;
            t.speedBefore = t.ramp ? length(velocity) : length2D(velocity);
            t.speedAfter = t.ramp ? length(p.velocity) : speed;
            t.flown = length2D(p.origin - lastSupport);
            addMargins(t, course.world(), p, normal, {velocity.x, velocity.y, 0});
            r.touches.push_back(t);
        }
        inAir = 0;
        lastSupport = p.origin;
    }
    r.finished = run.phase() == RunPhase::Finished;
    r.ticks = run.ticks();
    r.seconds = run.seconds();
    r.lastStage = run.stage();
    return r;
}

std::string describe(const RunReport& r, const Course& course, const std::vector<Node>& steps) {
    std::string text;
    append(text, "%s in %.2f s, top speed %.0f u/s\n\nstage  seconds\n", r.finished ? "finished" : "not finished",
           double(r.seconds), double(r.topSpeed));
    for (const StageTime& s : r.stages) append(text, "%5u  %7.2f\n", s.stage, double(s.seconds));

    text += "\nroute point                     seconds  speed  distance\n";
    for (const PointPassed& p : r.points) {
        const RoutePoint& point = course.route().points()[p.point];
        append(text, "%4zu (%7.0f %7.0f %6.0f)  %7.2f  %5.0f  %8.0f%s\n", p.point + 1, double(point.position.x),
               double(point.position.y), double(point.position.z), double(p.seconds), double(p.speed),
               double(p.distance), p.distance > point.radius ? "  outside its radius" : "");
    }

    append(text, "\nLandings and ramp entries. Margins are the units left on the surface, up to %.0f: before, after,\n"
                 "left and right of a landing, and back, ahead, up and down the face of a ramp. Needed is the share\n"
                 "of the flown distance without which it would have fallen short.\n"
                 "seconds  what     feet                    speed      before after  left right  needed\n",
           double(kFarMargin));
    for (const Touch& t : r.touches) {
        append(text, "%7.2f  %-7s (%6.0f %6.0f %6.0f)  %4.0f>%-4.0f  %5.0f %5.0f %5.0f %5.0f  %5.0f%%",
               double(t.seconds), t.ramp ? "ramp" : "landing", double(t.feet.x), double(t.feet.y), double(t.feet.z),
               double(t.speedBefore), double(t.speedAfter), double(t.before), double(t.after), double(t.left),
               double(t.right), double(t.needed() * 100));
        for (const Node& step : steps)
            if (step.ticks == t.tick && step.share < 1) append(text, "  %.0f%% of tries worked", double(step.share * 100));
        append(text, "%s\n", t.needed() > kDemanding ? "  demanding" : "");
    }
    return text;
}

}  // namespace bhop::bot
