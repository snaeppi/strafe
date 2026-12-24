#include "route.h"

#include <array>
#include <fstream>
#include <sstream>

namespace bhop::bot {
namespace {

constexpr float kSpacing = 16;
constexpr float kBeyondFinish = 2000;  // so that a player can aim ahead until the end

Vec3 horizontal(Vec3 v) { return normalize({v.x, v.y, 0}); }

}  // namespace

Route::Route(std::vector<RoutePoint> points) : points_(std::move(points)) {
    float along = 0;
    alongOfPoint_.push_back(0);
    for (size_t i = 1; i < points_.size(); ++i) {
        along += bhop::length(points_[i].position - points_[i - 1].position);
        alongOfPoint_.push_back(along);
    }
    size_t leg = 0;
    Vec3 direction = horizontal(points_[1].position - points_[0].position);
    for (float s = 0; s <= along + kBeyondFinish; s += kSpacing) {
        while (leg + 2 < points_.size() && s >= alongOfPoint_[leg + 1]) ++leg;
        const RoutePoint &a = points_[leg], &b = points_[leg + 1];
        // A vertical leg keeps the direction of the one before it.
        if (const Vec3 d = horizontal(b.position - a.position); d != Vec3{}) direction = d;
        const float legLength = std::max(alongOfPoint_[leg + 1] - alongOfPoint_[leg], 1e-3f);
        const float t = (s - alongOfPoint_[leg]) / legLength;
        const Vec3 position = t <= 1 ? lerp(a.position, b.position, t)
                                     : b.position + direction * (s - alongOfPoint_[leg + 1]);
        samples_.push_back({position, direction, a.radius + (b.radius - a.radius) * std::min(t, 1.0f)});
    }
}

size_t Route::sampleAt(float along) const {
    return std::min(size_t(std::max(along, 0.0f) / kSpacing), samples_.size() - 2);
}
Vec3 Route::at(float along) const {
    const size_t i = sampleAt(along);
    const float t = std::clamp(along / kSpacing - float(i), 0.0f, 1.0f);
    return lerp(samples_[i].position, samples_[i + 1].position, t);
}
Vec3 Route::direction(float along) const { return samples_[sampleAt(along)].direction; }
float Route::radius(float along) const { return samples_[sampleAt(along)].radius; }

float Route::follow(float along, Vec3 position) const {
    const auto distance2 = [&](size_t i) {
        const Vec3 d = position - samples_[i].position;
        return dot(d, d);
    };
    // The far steps let a player who cuts a corner catch up with the route behind it.
    constexpr std::array<size_t, 11> kAhead = {1, 2, 3, 4, 5, 6, 8, 12, 16, 24, 32};
    size_t here = sampleAt(along);
    float best = distance2(here);
    for (size_t from = samples_.size(); from != here;) {
        from = here;
        for (const size_t ahead : kAhead) {
            if (from + ahead >= samples_.size() - 1) break;
            if (const float d = distance2(from + ahead); d < best) best = d, here = from + ahead;
        }
    }
    while (here > 0 && distance2(here - 1) < best) best = distance2(--here);
    const Vec3 leg = samples_[here + 1].position - samples_[here].position;
    const float t = dot(position - samples_[here].position, leg) / std::max(dot(leg, leg), 1e-6f);
    return (float(here) + std::clamp(t, 0.0f, 1.0f)) * kSpacing;
}

std::optional<Route> loadRoute(const std::string& path, std::string& error) {
    std::ifstream file(path);
    if (!file) {
        error = "cannot read " + path;
        return std::nullopt;
    }
    std::vector<RoutePoint> points;
    std::string line;
    for (int number = 1; std::getline(file, line); ++number) {
        if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
        std::istringstream in(line);
        RoutePoint p;
        std::string rest;
        if (!(in >> p.position.x >> p.position.y >> p.position.z >> p.radius) || in >> rest ||
            !std::isfinite(dot(p.position, p.position)) || !(p.radius > 0)) {
            error = path + ":" + std::to_string(number) + ": expected `x y z radius`, got `" + line + "`";
            return std::nullopt;
        }
        points.push_back(p);
    }
    if (points.size() < 2 || length(points.back().position - points.front().position) < 1) {
        error = path + ": a route needs at least two different points";
        return std::nullopt;
    }
    return Route(std::move(points));
}

}  // namespace bhop::bot
