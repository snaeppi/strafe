#include "pitch.h"

#include <numbers>

namespace bhop::bot {
namespace {

// Gaussian average over time. The ends continue straight on.
std::vector<Vec3> smooth(const std::vector<Vec3>& path, float sigmaTicks) {
    const int reach = int(3 * sigmaTicks), last = int(path.size()) - 1;
    const Vec3 lastStep = last > 0 ? path[size_t(last)] - path[size_t(last - 1)] : Vec3{};
    const auto at = [&](int i) {
        if (i > last) return path[size_t(last)] + lastStep * float(i - last);
        return path[size_t(std::max(i, 0))];
    };
    std::vector<Vec3> out(path.size());
    for (int i = 0; i <= last; ++i) {
        Vec3 sum;
        float weights = 0;
        for (int k = -reach; k <= reach; ++k) {
            const float x = float(k) / sigmaTicks, w = std::exp(-x * x / 2);
            sum += at(i + k) * w;
            weights += w;
        }
        out[size_t(i)] = sum * (1 / weights);
    }
    return out;
}

}  // namespace

void setPitch(const Course& course, std::vector<Command>& commands) {
    if (commands.empty()) return;
    const float dt = course.config().tick;
    Attempt attempt = course.spawn();
    std::vector<Vec3> feet;
    for (const Command& c : commands) {
        course.tick(attempt, c);
        feet.push_back(attempt.player.origin);
    }
    // Long enough to average out single hops, which last 0.75 s.
    const std::vector<Vec3> path = smooth(feet, 0.35f / dt);

    constexpr float kLookAhead = 0.8f;           // seconds
    constexpr float kEye = 64, kAimHeight = 24;  // above the feet, now and there
    constexpr float kNearest = 220, kSteepest = 40;
    const size_t last = path.size() - 1, ahead = std::min(size_t(kLookAhead / dt), last);
    std::vector<Vec3> pitch;
    for (size_t i = 0; i <= last; ++i) {
        const size_t from = std::min(i, last - ahead);  // keeps looking the same way at the end
        const Vec3 way = path[from + ahead] - path[from];
        const float down = std::atan2(kEye - kAimHeight - way.z, std::max(length2D(way), kNearest));
        pitch.push_back({std::clamp(down * 180 / std::numbers::pi_v<float>, -kSteepest, kSteepest), 0, 0});
    }
    pitch = smooth(pitch, 0.15f / dt);
    for (size_t i = 0; i <= last; ++i) {
        const float settled = 1 - std::exp(-float(i) * dt / 0.4f);  // players spawn looking level
        commands[i].pitch = pitch[i].x * settled;
    }
}

}  // namespace bhop::bot
