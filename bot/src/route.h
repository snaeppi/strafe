#pragma once
// The intended line through a map, as given by its author in route.txt.
#include <optional>
#include <string>
#include <vector>

#include "bhop/math.h"

namespace bhop::bot {

struct RoutePoint {
    Vec3 position;  // feet
    float radius;
};

// Positions on the route are arc lengths in units, called `along` everywhere.
class Route {
public:
    explicit Route(std::vector<RoutePoint> points);

    const std::vector<RoutePoint>& points() const { return points_; }
    float alongOf(size_t point) const { return alongOfPoint_[point]; }
    float length() const { return alongOfPoint_.back(); }

    Vec3 at(float along) const;
    Vec3 direction(float along) const;  // horizontal unit vector
    float radius(float along) const;

    // Where on the route a player at `position` is who was at `along` a moment ago. Never jumps to
    // a distant part of a route that passes the same place twice.
    float follow(float along, Vec3 position) const;

private:
    struct Sample {
        Vec3 position, direction;
        float radius;
    };
    size_t sampleAt(float along) const;

    std::vector<RoutePoint> points_;
    std::vector<float> alongOfPoint_;
    std::vector<Sample> samples_;  // every kSpacing units, continues straight on after the finish
};

// Reads `x y z radius` lines. On failure returns nullopt and sets error.
std::optional<Route> loadRoute(const std::string& path, std::string& error);

}  // namespace bhop::bot
