#include "check.h"
#include "scene.h"

using namespace test;

namespace {

// Speed after one tick of holding `side` with the wish direction at `angle` to a velocity v:
// the added speed is limited both by the acceleration and by 30 - v*cos(angle).
double strafedSpeed(double v, double angle, double airAccelerate, double dt, double surfaceFriction) {
    const double along = v * std::cos(angle);
    const double gain = std::min(airAccelerate * 250 * dt * surfaceFriction, 30 - along);
    if (gain <= 0) return v;
    return std::sqrt(v * v + 2 * gain * along + gain * gain);
}

}  // namespace

TEST(one_tick_of_air_strafing) {
    const World world = floorWorld();
    for (const float airAccelerate : {10.0f, 100.0f, 150.0f, 1000.0f})
        for (const float dt : {0.01f, 0.015f})
            for (const float v : {250.0f, 400.0f, 1000.0f, 3000.0f})
                for (const double degrees : {60.0, 80.0, 85.0, 88.0, 89.5, 90.0, 92.0, 100.0, 135.0, 180.0}) {
                    MoveConfig config = preset(PresetId::Surf);
                    config.tick = dt;
                    config.airAccelerate = airAccelerate;
                    Player p(world, config, {0, 0, 4000}, {v, 0, -200});
                    // Holding left, the wish direction is 90 degrees to the left of the view.
                    p.tick(keys(0, -1, float(degrees - 90)));
                    const double expected =
                        strafedSpeed(double(v), degrees * std::numbers::pi / 180, double(airAccelerate), double(dt), 1);
                    CHECK_NEAR(p.speed(), expected, 0.002);
                }
    // By hand: 1000 u/s, 90 degrees, 30 units allowed: sqrt(1000^2 + 30^2).
    CHECK_NEAR(strafedSpeed(1000, std::numbers::pi / 2, 1000, 0.01, 1), 1000.44990, 1e-4);
    // Air accelerate 10 allows 10 * 250 * 0.015 = 37.5 at 66 ticks and 25 at 100, so only the
    // latter is below the cap of 30.
    CHECK_NEAR(strafedSpeed(400, std::numbers::pi / 2, 10, 0.01, 1), std::hypot(400, 25), 1e-6);
}

TEST(strafing_is_a_quarter_as_strong_while_rising_slowly) {
    const World world = floorWorld();
    const MoveConfig config = preset(PresetId::Stock);
    struct { float rising; double friction; } const examples[] = {{300, 1}, {100, 0.25}, {-100, 1}};
    for (const auto& [rising, friction] : examples) {
        Player p(world, config, {0, 0, 4000}, {400, 0, rising});
        p.tick();
        p.tick(keys(0, -1));
        CHECK_NEAR(p.speed(), strafedSpeed(400, std::numbers::pi / 2, 10, 0.015, friction), 0.002);
    }
}

TEST(holding_forward_in_the_air_gains_nothing_past_30) {
    const World world = floorWorld();
    for (const PresetId id : {PresetId::Stock, PresetId::Bhop, PresetId::Surf}) {
        for (const float start : {0.0f, 20.0f, 30.0f, 250.0f, 1200.0f}) {
            Player p(world, preset(id), {0, 0, 7000}, {start, 0, 0});
            p.ticks(100, keys(1, 0));
            CHECK_NEAR(p.speed(), std::max(start, 30.0f), 0.001);
        }
    }
}

TEST(free_fall_and_the_speed_limit) {
    const World world = floorWorld();
    Player p(world, preset(PresetId::Surf), {0, 0, 7000});
    p.ticks(100);
    CHECK_NEAR(p.state.velocity.z, -1200, 0.05);
    CHECK_NEAR(p.height(), 7000 - 0.5 * kGravity * 1.5 * 1.5, 0.05);

    Player fast(world, preset(PresetId::Surf), {0, 0, 7000}, {9000, -9000, 9000});
    fast.tick();
    CHECK_NEAR(fast.state.velocity.x, 3500, 0);
    CHECK_NEAR(fast.state.velocity.y, -3500, 0);
    CHECK_NEAR(fast.state.velocity.z, 3500 - 6, 0.001);
}

TEST(circle_strafing_gains_speed_over_a_hop) {
    const World world = floorWorld();
    Player p(world, preset(PresetId::Bhop), {0, 0, 1}, {300, 0, 0});
    float yaw = 0;
    for (int i = 0; i < 740; ++i) {
        yaw = std::atan2(p.state.velocity.y, p.state.velocity.x) * 180 / std::numbers::pi_v<float>;
        p.tick(keys(0, -1, yaw, kJump));
    }
    // Every airborne tick adds 30 units across the velocity: v^2 grows by 900 a tick.
    CHECK_NEAR(p.speed(), std::sqrt(300 * 300 + 740 * 900), 5);
}
