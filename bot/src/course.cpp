#include "course.h"

#include <cstring>
#include <limits>
#include <numbers>

namespace bhop::bot {

using bmap::Volume;
using bmap::VolumeKind;

Course::Course(MapData map, Route route)
    : name_(map.meta.name, strnlen(map.meta.name, sizeof map.meta.name)),
      preset_(PresetId(map.meta.preset)), config_(bhop::preset(preset_)), world_(std::move(map)),
      route_(std::move(route)) {
    if (const auto& rules = world_.data().rules) config_.maxVelocity = rules->maxVelocity;
    for (const Volume& v : world_.data().volumes)
        (VolumeKind(v.kind) == VolumeKind::Push     ? pushes_
         : VolumeKind(v.kind) == VolumeKind::NoJump ? noJump_
                                                    : triggers_)
            .push_back(v);

    checkpointEnds_.assign(world_.data().meta.stageCount, 0);
    for (const Volume& v : triggers_)
        if (VolumeKind(v.kind) == VolumeKind::Checkpoint)
            checkpointEnds_[v.stage] = std::max(checkpointEnds_[v.stage], endOf(v));
}

// Where the route leaves a volume for the last time, or passes it if it does not enter.
float Course::endOf(const Volume& volume) const {
    constexpr float kStep = 16;
    for (const float reach : {0.0f, 64.0f, 128.0f, 256.0f, 512.0f}) {
        Aabb hull = playerHull(DuckPhase::Standing);
        hull.min -= Vec3{reach, reach, reach};
        hull.max += Vec3{reach, reach, reach};
        for (float along = route_.length(); along > 0; along -= kStep)
            if (world_.overlaps(volume, hull, route_.at(along))) return along;
    }
    return route_.length();
}

std::optional<uint32_t> Course::missedStage(const Attempt& a, float along) const {
    constexpr float kMargin = 64;  // units past the end in which a player still touches it
    const uint32_t next = a.stage + 1;
    if (next >= checkpointEnds_.size()) return std::nullopt;
    const bool past = a.phase == RunPhase::Finished || along > checkpointEnds_[next] + kMargin;
    return past ? std::optional(next) : std::nullopt;
}

Attempt Course::spawn() const {
    Attempt a;
    a.player.origin = world_.data().spawns.at(0).origin;
    return a;
}

// Follows a teleport that belongs to the way through the map. Any other is a mistake.
void Course::sendOn(Attempt& a, const Volume& volume, float yaw) const {
    if (volume.target == 0) {
        a.failed = true;
        return;
    }
    const bmap::Teleport& t = world_.data().teleports[volume.target - 1];
    const bool warp = VolumeKind(volume.kind) == VolumeKind::Warp;
    teleport(a.player, t, warp, yaw);
    if (!warp && !inLaterStage(world_, a.player, a.stage)) a.failed = true;
    a.lingerTicks = 0;
}

TickEvents Course::tick(Attempt& a, const Command& given) const {
    Command cmd = given;
    for (const Volume& v : noJump_)
        if (world_.overlaps(v, playerHull(a.player.duck), a.player.origin)) cmd.buttons &= uint8_t(~kJump);
    const Vec3 lastPush = a.player.baseVelocity;
    a.player.baseVelocity = {};
    bool pushed = false;
    for (const Volume& v : pushes_) {
        if (!world_.overlaps(v, playerHull(a.player.duck), a.player.origin)) continue;
        a.player.baseVelocity = v.param;
        pushed = true;
    }
    if (!pushed) a.player.velocity += lastPush;
    const TickEvents events = step(a.player, cmd, config_, world_);

    bool inStart = false, inFinish = false, lingering = false;
    float lingerLimit = 0, speedLimit = std::numeric_limits<float>::infinity();
    const Volume *reset = nullptr, *warp = nullptr;
    uint32_t reached = 0;
    for (const Volume& v : triggers_) {
        if (!world_.overlaps(v, playerHull(a.player.duck), a.player.origin)) continue;
        switch (VolumeKind(v.kind)) {
            case VolumeKind::Start: inStart = true; break;
            case VolumeKind::Finish: inFinish = true; break;
            case VolumeKind::Reset: reset = reset ? reset : &v; break;
            case VolumeKind::Warp: warp = warp ? warp : &v; break;
            case VolumeKind::Cancel: a.failed = true; break;
            case VolumeKind::SpeedLimit: speedLimit = std::min(speedLimit, v.param.x); break;
            case VolumeKind::Linger:
                if (!a.player.onGround()) break;
                lingerLimit = lingering ? std::min(lingerLimit, v.param.x) : v.param.x;
                lingering = true;
                break;
            case VolumeKind::Checkpoint: reached = std::max(reached, v.stage); break;
            case VolumeKind::Push:
            case VolumeKind::NoJump: break;
        }
    }
    if (reached > a.stage + 1) a.failed = true;
    a.stage = std::max(a.stage, reached);
    if (inStart) a.phase = RunPhase::Armed;
    else if (a.phase == RunPhase::Armed) a.phase = RunPhase::Running;
    if (inFinish && a.phase == RunPhase::Running) a.phase = RunPhase::Finished;
    a.lingerTicks = lingering ? a.lingerTicks + 1 : 0;
    // One tick stricter than Run, which allows for rounding.
    if (lingering && float(a.lingerTicks + 1) >= lingerLimit / config_.tick) a.failed = true;
    if (const float speed = length2D(a.player.velocity); a.player.onGround() && speed > speedLimit) {
        a.player.velocity.x *= speedLimit / speed;
        a.player.velocity.y *= speedLimit / speed;
    }
    if (const Volume* const taken = reset ? reset : warp) sendOn(a, *taken, given.yaw);
    return events;
}

float headingOf(Vec3 v) { return std::atan2(v.y, v.x) * 180 / std::numbers::pi_v<float>; }

float angleBetween(float from, float to) { return std::remainder(to - from, 360.0f); }

}  // namespace bhop::bot
