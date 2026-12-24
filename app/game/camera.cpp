#include "game/camera.h"

#include <cmath>
#include <numbers>

#include "game/units.h"

namespace strafe {
namespace {

constexpr float kRadians = std::numbers::pi_v<float> / 180;
constexpr float kCameraRadius = 12;

bhop::Vec3 direction(float yaw, float pitch) {
    const float y = yaw * kRadians, p = pitch * kRadians;
    return {std::cos(p) * std::cos(y), std::cos(p) * std::sin(y), -std::sin(p)};
}
bhop::Vec3 rightOf(float yaw) { return {std::sin(yaw * kRadians), -std::cos(yaw * kRadians), 0}; }

CameraPose aim(bhop::Vec3 eye, bhop::Vec3 target) {
    const bhop::Vec3 d = target - eye;
    return {eye, std::atan2(d.y, d.x) / kRadians, -std::atan2(d.z, bhop::length2D(d)) / kRadians};
}

float ease(float t) { return t * t * (3 - 2 * t); }

// How free the view is of ceilings, posts and walls close to the camera, from 0 to 1. The lower half of
// the picture does not count, there the way itself is close.
float openness(const bhop::World& world, const CameraPose& pose) {
    constexpr float kFar = 900;
    const bhop::Aabb ray{};
    float sum = 0;
    int rays = 0;
    for (float up = 0; up <= 27; up += 9)
        for (float across = -36; across <= 36; across += 12, ++rays)
            sum += world.sweep(ray, pose.eye, pose.eye + direction(pose.yaw + across, pose.pitch - up) * kFar).fraction;
    return sum / float(rays);
}

}  // namespace

bhop::Vec3 clearPath(const bhop::World& world, bhop::Vec3 from, bhop::Vec3 to) {
    const bhop::Aabb box{{-kCameraRadius, -kCameraRadius, -kCameraRadius}, {kCameraRadius, kCameraRadius, kCameraRadius}};
    const bhop::Trace t = world.sweep(box, from, to);
    return t.startSolid ? from : t.end;
}

CameraPose chase(const bhop::World& world, bhop::Vec3 target, float yaw, float pitch) {
    const float down = std::clamp(pitch * 0.5f + 14, -30.0f, 60.0f);
    const bhop::Vec3 head = target + bhop::Vec3{0, 0, 60};
    return {clearPath(world, head, head - direction(yaw, down) * 190), yaw, down};
}

ScenicCamera::ScenicCamera(const bhop::World& world, const Track* route) {
    if (route && route->motions.size() > 1) {
        // Between the start and the finish, away from both ends where the view is often a wall.
        const size_t first = route->start, last = route->motions.size() - 1;
        const auto shotAt = [&](float along) {
            const Motion& m = route->at(first + size_t(float(last - first) * along));
            return shotOf(world, m.origin, m.speed() > 50 ? std::atan2(m.velocity.y, m.velocity.x) / kRadians : m.yaw);
        };
        for (const float along : {0.04f, 0.22f, 0.4f, 0.58f, 0.76f}) {
            Shot best;
            float most = -1;
            // Somewhere else nearby only if one sees clearly more from there.
            for (const float aside : {0.0f, 0.02f, -0.02f, 0.04f, 0.06f, 0.08f}) {
                const Shot shot = shotAt(along + aside);
                const float score = std::min(openness(world, shot.from), openness(world, shot.to)) - 2 * std::abs(aside);
                if (score > most) most = score, best = shot;
            }
            shots_.push_back(best);
        }
        return;
    }
    for (const bhop::bmap::Spawn& s : world.data().spawns) shots_.push_back(shotOf(world, s.origin, s.yaw));
}

ScenicCamera::Shot ScenicCamera::shotOf(const bhop::World& world, bhop::Vec3 subject, float yaw) const {
    const bhop::Vec3 head = subject + bhop::Vec3{0, 0, 64};
    const float side = shots_.size() % 2 ? -1.0f : 1.0f;
    const bhop::Vec3 back = head - direction(yaw, 0) * 260 + bhop::Vec3{0, 0, 170};
    const bhop::Vec3 target = head + direction(yaw, 0) * 900 - bhop::Vec3{0, 0, 120};
    const bhop::Vec3 from = clearPath(world, head, back + rightOf(yaw) * (110 * side));
    const bhop::Vec3 to = clearPath(world, head, back - rightOf(yaw) * (110 * side) + direction(yaw, 0) * 140);
    return {aim(from, target), aim(to, target + rightOf(yaw) * (160 * side))};
}

ScenicCamera::Frame ScenicCamera::at(double seconds) const {
    if (shots_.empty()) return {{}, 0};
    const double shot = seconds / kShotSeconds;
    const Shot& s = shots_[size_t(shot) % shots_.size()];
    const float t = float(shot - std::floor(shot));
    const float edge = std::min(t, 1 - t) * float(kShotSeconds);  // seconds to the nearest cut
    const float fade = shots_.size() > 1 ? 1 - std::min(edge / 0.9f, 1.0f) : 0;
    const float e = shots_.size() > 1 ? t : ease(1 - std::abs(2 * t - 1));
    return {{bhop::lerp(s.from.eye, s.to.eye, e), s.from.yaw + wrapDegrees(s.to.yaw - s.from.yaw) * e,
             s.from.pitch + (s.to.pitch - s.from.pitch) * e},
            ease(fade)};
}

CameraPose ScenicCamera::thumbnail() const { return shots_.empty() ? CameraPose{} : at(kShotSeconds * 0.5).pose; }

void FreeCamera::move(float forward, float side, bool fast, float dt) {
    const bhop::Vec3 wish = direction(pose_.yaw, pose_.pitch) * forward + rightOf(pose_.yaw) * side;
    const bhop::Vec3 target = bhop::normalize(wish) * (fast ? 2400.0f : 800.0f);
    velocity_ = bhop::lerp(target, velocity_, std::exp(-dt * 9));
    pose_.eye += velocity_ * dt;
}

}  // namespace strafe
