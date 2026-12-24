#include "game/motion.h"

#include <cmath>
#include <numbers>

namespace strafe {
namespace {

constexpr float kStandableZ = 0.7f;
constexpr float kStairViewSpeed = 150;  // units per second, as in Source
constexpr float kMaxStair = 18;

}  // namespace

Motion observe(const bhop::Run& run, const bhop::World& world, const bhop::Command& cmd,
               const bhop::RunEvents& events) {
    const bhop::PlayerState& p = run.player();
    Motion m;
    m.origin = p.origin;
    m.velocity = p.velocity;
    m.eye = bhop::eyeHeight(p);
    m.height = bhop::playerHull(p.duck).max.z;
    m.yaw = events.facing.value_or(cmd.yaw);
    m.pitch = events.level ? 0 : cmd.pitch;
    m.landSpeed = events.move.landSpeed;
    m.ticks = run.ticks();
    m.stage = run.stage();
    m.phase = run.phase();
    m.forward = cmd.forward;
    m.side = cmd.side;
    m.buttons = cmd.buttons;
    m.grounded = p.onGround();
    m.jumped = events.move.jumped;
    m.landed = events.move.landed;
    m.teleported = events.reset || events.moved || (cmd.buttons & bhop::kRespawn);

    const auto& brushes = world.data().brushes;
    const auto kindOf = [&](uint32_t brush) {
        return brush < brushes.size() ? bhop::bmap::SurfaceKind(brushes[brush].surface) : bhop::bmap::SurfaceKind::Stone;
    };
    if (m.grounded) {
        m.surface = kindOf(p.groundBrush);
        return m;
    }
    for (uint32_t i = 0; i < events.move.contactCount; ++i) {
        const bhop::Contact& c = events.move.contacts[i];
        if (c.normal.z <= 0.05f || c.normal.z >= kStandableZ) continue;
        const float yaw = cmd.yaw * std::numbers::pi_v<float> / 180;
        const bhop::Vec3 right{std::sin(yaw), -std::cos(yaw), 0};
        m.surfing = true;
        m.surface = kindOf(c.brush);
        m.surfTilt = -bhop::dot(c.normal, right) / std::sqrt(1 - c.normal.z * c.normal.z);
    }
    return m;
}

bhop::Vec3 interpolateEye(const Motion& from, const Motion& to, float alpha) {
    return to.teleported ? to.eyePosition() : bhop::lerp(from.eyePosition(), to.eyePosition(), alpha);
}

bhop::Vec3 interpolateOrigin(const Motion& from, const Motion& to, float alpha) {
    return to.teleported ? to.origin : bhop::lerp(from.origin, to.origin, alpha);
}

void StairSmoother::tick(const Motion& from, const Motion& to, float dt) {
    if (to.teleported || !to.grounded) return reset();
    before_ = after_;
    const float climbed = from.grounded ? to.origin.z - from.origin.z : 0;
    // Walkable slopes never rise faster than they run, so this leaves only stairs.
    const float run = bhop::length2D(to.origin - from.origin);
    if (climbed > 2 && climbed > run * 1.1f) after_ -= climbed;
    after_ = std::clamp(after_ + kStairViewSpeed * dt, -kMaxStair, 0.0f);
}

Track simulate(const bhop::World& world, const bhop::Replay& replay) {
    Track track;
    track.preset = replay.preset;
    const bhop::MoveConfig config = bhop::preset(replay.preset);
    track.tick = config.tick;
    track.splits.assign(world.data().meta.stageCount, 0);
    track.motions.reserve(replay.commands.size() + 1);

    bhop::Run run(world, config);
    const bhop::Command first = replay.commands.empty() ? bhop::Command{} : replay.commands.front();
    track.motions.push_back(observe(run, world, first, {}));
    for (const bhop::Command& cmd : replay.commands) {
        const bhop::RunEvents events = run.tick(cmd);
        if (events.started) {
            track.start = uint32_t(track.motions.size());
            std::ranges::fill(track.splits, 0);
        }
        if (events.checkpoint && *events.checkpoint < track.splits.size()) track.splits[*events.checkpoint] = run.ticks();
        track.motions.push_back(observe(run, world, cmd, events));
        if (events.finished) {
            track.finishTicks = run.ticks();
            break;
        }
    }
    return track;
}

std::shared_ptr<const Track> retrace(const bhop::World& world, const bhop::Replay& replay) {
    auto track = std::make_shared<const Track>(simulate(world, replay));
    return track->finishTicks == replay.ticks ? track : nullptr;
}

}  // namespace strafe
