#include "bhop/run.h"

#include <algorithm>
#include <cmath>
#include <limits>
#include <numbers>

namespace bhop {

using bmap::Volume;
using bmap::VolumeKind;

namespace {

Vec3 turned(Vec3 v, float degrees) {
    const double angle = double(degrees) * std::numbers::pi / 180;
    const float c = float(std::cos(angle)), s = float(std::sin(angle));
    return {v.x * c - v.y * s, v.x * s + v.y * c, v.z};
}

}  // namespace

std::optional<float> teleport(PlayerState& player, const bmap::Teleport& t, bool warp, float yaw) {
    using bmap::VelocityRule;
    player.groundBrush = kNoBrush;
    if (warp) {
        const bool turns = t.yaw != 0;
        const Vec3 offset = player.origin - t.from;
        player.origin = t.origin + (turns ? turned(offset, t.yaw) : offset);
        if (!turns) return std::nullopt;
        player.velocity = turned(player.velocity, t.yaw);
        return yaw + t.yaw;
    }
    player.origin = t.origin;
    Vec3& v = player.velocity;
    switch (VelocityRule(t.velocity)) {
        case VelocityRule::Keep: break;
        case VelocityRule::Stop: v = {}; break;
        case VelocityRule::KeepFall: v = {0, 0, std::min(v.z, 0.0f)}; break;
        case VelocityRule::Redirect: v = turned({length2D(v), 0, v.z}, t.yaw); break;
    }
    if (t.flags & bmap::kTeleportTurnsView) return t.yaw;
    return std::nullopt;
}

bool inLaterStage(const World& world, const PlayerState& player, uint32_t stage) {
    return std::ranges::any_of(world.data().volumes, [&](const Volume& volume) {
        return VolumeKind(volume.kind) == VolumeKind::Checkpoint && volume.stage > stage &&
               world.overlaps(volume, playerHull(player.duck), player.origin);
    });
}

Run::Run(const World& world, const MoveConfig& config) : world_(world), config_(config) {
    if (const auto& rules = world.data().rules) config_.maxVelocity = rules->maxVelocity;
    spawn(0);
}

void Run::restart() {
    commands_.clear();
    phase_ = RunPhase::Idle;
    stage_ = 0;
    ticks_ = 0;
    respawnPending_ = false;
    spawn(0);
}

void Run::restartStage() {
    respawnPending_ = true;
    spawn(stage_);
}

void Run::spawn(uint32_t stage) {
    player_ = {};
    player_.origin = world_.data().spawns.at(stage).origin;
    lingerTicks_ = 0;
}

RunEvents Run::tick(const Command& cmd) {
    Command& recorded = commands_.emplace_back(cmd);
    if (respawnPending_) recorded.buttons |= kRespawn;
    respawnPending_ = false;
    if (recorded.buttons & kRespawn) spawn(stage_);

    RunEvents events;
    applyPush();
    events.move = step(player_, limited(recorded), config_, world_);
    if (phase_ == RunPhase::Running) ++ticks_;
    applyVolumes(recorded, events);
    return events;
}

void Run::applyPush() {
    const Vec3 lastPush = player_.baseVelocity;
    player_.baseVelocity = {};
    bool pushed = false;
    for (const Volume& volume : world_.data().volumes) {
        if (VolumeKind(volume.kind) != VolumeKind::Push ||
            !world_.overlaps(volume, playerHull(player_.duck), player_.origin))
            continue;
        player_.baseVelocity = volume.param;
        pushed = true;
    }
    // A player who leaves a booster keeps its speed.
    if (!pushed) player_.velocity += lastPush;
}

Command Run::limited(Command cmd) const {
    for (const Volume& volume : world_.data().volumes)
        if (VolumeKind(volume.kind) == VolumeKind::NoJump && (cmd.buttons & kJump) &&
            world_.overlaps(volume, playerHull(player_.duck), player_.origin))
            cmd.buttons &= uint8_t(~kJump);
    return cmd;
}

void Run::applyVolumes(const Command& cmd, RunEvents& events) {
    constexpr float kNoLimit = std::numeric_limits<float>::infinity();
    bool inStart = false, inFinish = false, cancelled = false;
    const Volume *warp = nullptr, *reset = nullptr, *linger = nullptr;  // the first of its kind counts
    float lingerLimit = kNoLimit, speedLimit = kNoLimit;
    uint32_t reached = 0;
    for (const Volume& volume : world_.data().volumes) {
        if (!world_.overlaps(volume, playerHull(player_.duck), player_.origin)) continue;
        switch (VolumeKind(volume.kind)) {
            case VolumeKind::Start: inStart = true; break;
            case VolumeKind::Finish: inFinish = true; break;
            case VolumeKind::Checkpoint: reached = std::max(reached, volume.stage); break;
            case VolumeKind::Reset: reset = reset ? reset : &volume; break;
            case VolumeKind::Linger:
                if (volume.param.x >= lingerLimit) break;
                lingerLimit = volume.param.x;
                linger = &volume;
                break;
            case VolumeKind::Warp: warp = warp ? warp : &volume; break;
            case VolumeKind::Cancel: cancelled = true; break;
            case VolumeKind::SpeedLimit: speedLimit = std::min(speedLimit, volume.param.x); break;
            case VolumeKind::Push:
            case VolumeKind::NoJump: break;
        }
    }

    if (inStart) {
        phase_ = RunPhase::Armed;
        ticks_ = 0;
        stage_ = 0;
    } else if (phase_ == RunPhase::Armed) {
        phase_ = RunPhase::Running;
        events.started = true;
    } else if (cancelled) {
        phase_ = RunPhase::Idle;
        ticks_ = 0;
    }
    if (reached > stage_) {
        stage_ = reached;
        events.checkpoint = reached;
    }
    if (inFinish && phase_ == RunPhase::Running) {
        phase_ = RunPhase::Finished;
        events.finished = true;
    }

    if (const float speed = length2D(player_.velocity); player_.onGround() && speed > speedLimit) {
        player_.velocity.x *= speedLimit / speed;
        player_.velocity.y *= speedLimit / speed;
    }

    constexpr float kRounding = 1e-3f;
    const bool lingering = lingerLimit < kNoLimit && player_.onGround();
    lingerTicks_ = lingering ? lingerTicks_ + 1 : 0;
    if (!reset && lingering && float(lingerTicks_) >= lingerLimit / config_.tick - kRounding) reset = linger;
    const Volume* const taken = reset ? reset : warp;
    if (!taken) return;
    if (taken->target == 0) {
        spawn(stage_);
        events.reset = true;
        return;
    }
    const bmap::Teleport& t = world_.data().teleports[taken->target - 1];
    events.facing = teleport(player_, t, taken == warp, cmd.yaw);
    events.level = events.facing && taken != warp;
    events.moved = true;
    events.reset = taken != warp && !inLaterStage(world_, player_, stage_);
    lingerTicks_ = 0;
}

}  // namespace bhop
