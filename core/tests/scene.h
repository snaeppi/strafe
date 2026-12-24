#pragma once
// Small worlds and a player to drive through them.
#include <numbers>
#include <random>
#include <vector>

#include "bhop/movement.h"

namespace test {

using namespace bhop;

inline constexpr double kGravity = 800;
inline constexpr double kFarFallen = -200;

inline World makeWorld(auto&& build) {
    MapData map;
    build(map);
    return World(std::move(map));
}
// A floor with its surface at z = 0.
inline World floorWorld() {
    return makeWorld([](MapData& map) { addBox(map, {-8000, -8000, -64}, {8000, 8000, 0}); });
}

struct Player {
    const World& world;
    MoveConfig config;
    PlayerState state;

    Player(const World& w, const MoveConfig& c, Vec3 origin, Vec3 velocity = {}) : world(w), config(c) {
        state.origin = origin;
        state.velocity = velocity;
    }
    TickEvents tick(const Command& cmd = {}) { return step(state, cmd, config, world); }
    void ticks(int count, const Command& cmd = {}) {
        for (int i = 0; i < count; ++i) tick(cmd);
    }
    double speed() const { return std::hypot(double(state.velocity.x), double(state.velocity.y)); }
    double height() const { return double(state.origin.z); }
};
// Standing still on a floor at z = 0.
inline Player standing(const World& world, const MoveConfig& config) {
    Player p(world, config, {0, 0, 0.5f});
    p.ticks(10);
    return p;
}

inline Command keys(int forward, int side, float yaw = 0, uint8_t buttons = 0) {
    return {yaw, 0, int8_t(forward), int8_t(side), buttons};
}

inline Vec3 rotateZ(Vec3 v, double degrees) {
    const double r = degrees * std::numbers::pi / 180;
    return {float(v.x * std::cos(r) - v.y * std::sin(r)), float(v.x * std::sin(r) + v.y * std::cos(r)), v.z};
}

struct Random {
    std::mt19937 engine;
    explicit Random(uint32_t seed) : engine(seed) {}
    // Built from raw bits because the standard distributions differ between libraries.
    double unit() { return double(engine()) / 4294967296.0; }
    float in(double lo, double hi) { return float(lo + (hi - lo) * unit()); }
    int whole(int lo, int hi) { return lo + int(engine() % uint32_t(hi - lo + 1)); }
    Vec3 point(Vec3 lo, Vec3 hi) { return {in(lo.x, hi.x), in(lo.y, hi.y), in(lo.z, hi.z)}; }
};

}  // namespace test
