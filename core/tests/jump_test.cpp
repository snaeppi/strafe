// Expected numbers follow from the spec's tick: gravity is applied in halves around the move, so
// after n ticks of flight the feet are at n*v1*dt - g*dt^2*n*(n-1)/2, v1 being the speed the first
// move uses. That is impulse - g*dt for a standing jump and impulse - g*dt/2 for a ducked one.
#include "check.h"
#include "scene.h"

using namespace test;

namespace {

const double kImpulse = std::sqrt(2 * kGravity * 57);

double flightHeight(double firstSpeed, double dt, int n) {
    return n * firstSpeed * dt - kGravity * dt * dt * n * (n - 1) / 2;
}
struct Flight {
    double apex = 0;
    int ticks = 0;
};
Flight expectedFlight(double firstSpeed, double dt) {
    constexpr double kGroundProbe = 2;  // the player counts as standing this far above the floor
    Flight f;
    while (true) {
        const double height = flightHeight(firstSpeed, dt, ++f.ticks);
        f.apex = std::max(f.apex, height);
        if (height < f.apex && height < kGroundProbe) return f;
    }
}
Flight fly(Player& p, uint8_t buttons) {
    const double start = p.height();
    Flight f;
    p.tick(keys(0, 0, 0, uint8_t(kJump | buttons)));
    CHECK(!p.state.onGround());
    f = {p.height() - start, 1};
    while (!p.state.onGround() && f.ticks < 1000) {
        p.tick(keys(0, 0, 0, buttons));
        f.apex = std::max(f.apex, p.height() - start);
        ++f.ticks;
    }
    return f;
}

MoveConfig atTick(float tick) {
    MoveConfig config = preset(PresetId::Stock);
    config.tick = tick;
    return config;
}

}  // namespace

TEST(standing_jump) {
    const World world = floorWorld();
    for (const float dt : {0.01f, 0.015f}) {
        Player p = standing(world, atTick(dt));
        const Flight expected = expectedFlight(kImpulse - kGravity * double(dt), double(dt));
        const Flight actual = fly(p, 0);
        CHECK_NEAR(actual.apex, expected.apex, 0.002);
        CHECK(actual.ticks == expected.ticks);
    }
    // The same numbers worked out by hand.
    CHECK_NEAR(expectedFlight(kImpulse - 8, 0.01).apex, 55.4975, 0.001);
    CHECK(expectedFlight(kImpulse - 8, 0.01).ticks == 74);
    CHECK_NEAR(expectedFlight(kImpulse - 12, 0.015).apex, 54.7475, 0.001);
    CHECK(expectedFlight(kImpulse - 12, 0.015).ticks == 49);
}

TEST(ducked_jump_leaves_faster) {
    const World world = floorWorld();
    for (const float dt : {0.01f, 0.015f}) {
        Player p = standing(world, atTick(dt));
        p.ticks(100, keys(0, 0, 0, kDuck));
        CHECK(p.state.duck == DuckPhase::Ducked);
        const Flight actual = fly(p, kDuck);
        const Flight expected = expectedFlight(kImpulse - kGravity * double(dt) / 2, double(dt));
        CHECK_NEAR(actual.apex, expected.apex, 0.002);
        CHECK(actual.ticks == expected.ticks);
        CHECK_NEAR(actual.apex, 57, 0.01);
    }
}

TEST(jump_during_duck_transition_leaves_like_a_ducked_one) {
    const World world = floorWorld();
    Player p = standing(world, atTick(0.01f));
    p.ticks(5, keys(0, 0, 0, kDuck));
    CHECK(p.state.duck == DuckPhase::GoingDown);
    p.tick(keys(0, 0, 0, kDuck | kJump));
    CHECK_NEAR(p.state.velocity.z, kImpulse - 4 - 4, 0.001);
}

TEST(jump_works_while_standing_up_from_a_duck) {
    const World world = floorWorld();
    Player p = standing(world, preset(PresetId::Bhop));
    p.ticks(60, keys(0, 0, 0, kDuck));
    p.tick();
    CHECK(p.state.duck == DuckPhase::GoingUp);
    CHECK(p.tick(keys(0, 0, 0, kJump)).jumped);
    CHECK_NEAR(p.state.velocity.z, kImpulse - 4 - 4, 0.001);

    Player tapped = standing(world, preset(PresetId::Bhop));
    tapped.ticks(10, keys(0, 0, 0, kDuck));
    tapped.tick();
    CHECK(tapped.state.duck == DuckPhase::RisingBack);
    CHECK(tapped.tick(keys(0, 0, 0, kJump)).jumped);
    CHECK_NEAR(tapped.state.velocity.z, kImpulse - 4 - 4, 0.001);
}

TEST(held_jump_needs_release_in_stock) {
    const World world = floorWorld();
    Player stock = standing(world, preset(PresetId::Stock));
    int jumps = 0;
    for (int i = 0; i < 400; ++i) jumps += stock.tick(keys(0, 0, 0, kJump)).jumped;
    CHECK(jumps == 1);
    stock.tick();
    CHECK(stock.tick(keys(0, 0, 0, kJump)).jumped);

    // A press in the air counts as held on landing.
    Player early(world, preset(PresetId::Stock), {0, 0, 40});
    while (!early.state.onGround()) early.tick(keys(0, 0, 0, kJump));
    CHECK(!early.tick(keys(0, 0, 0, kJump)).jumped);

    Player holding = standing(world, preset(PresetId::Bhop));
    jumps = 0;
    for (int i = 0; i < 740; ++i) jumps += holding.tick(keys(0, 0, 0, kJump)).jumped;
    CHECK(jumps == 10);  // 74 ticks per hop
}

TEST(landing_reports_the_fall_speed_once) {
    const World world = floorWorld();
    Player p(world, preset(PresetId::Bhop), {0, 0, 200});
    int landings = 0;
    float reported = 0, before = 0;
    for (int i = 0; i < 200; ++i) {
        const float falling = -p.state.velocity.z;
        const TickEvents e = p.tick();
        if (e.landed) {
            ++landings;
            reported = e.landSpeed;
            before = falling;
        }
    }
    CHECK(landings == 1);
    CHECK_NEAR(reported, before, 0);
    CHECK_NEAR(reported, std::sqrt(2 * kGravity * 200), 10);
}

TEST(perfect_hop_keeps_speed_and_a_late_one_pays_one_tick_of_friction) {
    const World world = floorWorld();
    for (const PresetId id : {PresetId::Bhop, PresetId::Surf}) {
        const MoveConfig config = preset(id);
        for (const int late : {0, 1, 2}) {
            Player p(world, config, {-3000, 0, 30}, {600, 0, 0});
            while (!p.state.onGround()) p.tick();
            CHECK_NEAR(p.speed(), 600, 0.001);
            p.ticks(late);
            CHECK(p.tick(keys(0, 0, 0, kJump)).jumped);
            CHECK_NEAR(p.speed(), 600 * std::pow(1 - 4 * double(config.tick), late), 0.01);
        }
    }
    Player p(world, preset(PresetId::Bhop), {-7000, 0, 1}, {600, 0, 0});
    int jumps = 0;
    for (int i = 0; i < 2000; ++i) jumps += p.tick(keys(0, 0, 0, kJump)).jumped;
    CHECK(jumps >= 26);
    CHECK_NEAR(p.speed(), 600, 0.01);
}

TEST(stock_limits_hop_speed) {
    const World world = floorWorld();
    Player p(world, preset(PresetId::Stock), {0, 0, 30}, {400, 0, 0});
    while (!p.state.onGround()) p.tick();
    p.tick(keys(0, 0, 0, kJump));
    // The limit applies to the 3D speed, which already holds half a tick of gravity.
    const double scale = 286 / std::hypot(400, 6);
    CHECK_NEAR(p.speed(), 400 * scale, 0.01);
    CHECK_NEAR(p.state.velocity.z, -6 * scale + kImpulse - 12, 0.01);

    Player slow(world, preset(PresetId::Stock), {0, 0, 30}, {280, 0, 0});
    while (!slow.state.onGround()) slow.tick();
    slow.tick(keys(0, 0, 0, kJump));
    CHECK_NEAR(slow.speed(), 280, 0.01);
}

TEST(stamina_lowers_the_next_jump_and_drags_on_the_ground) {
    const World world = floorWorld();
    const MoveConfig config = preset(PresetId::Stock);
    Player p = standing(world, config);
    p.tick(keys(0, 0, 0, kJump));
    CHECK_NEAR(p.state.velocity.z, kImpulse - 18, 0.01);  // nothing to pay on the first jump
    int ticks = 1;
    while (!p.state.onGround()) p.tick(), ++ticks;
    CHECK(ticks == 49);
    p.tick(keys(0, 0, 0, kJump));
    const double stamina = 25.0 / 19 - 49 * 0.015;
    CHECK_NEAR(p.state.velocity.z, (kImpulse - 6) * (1 - 0.19 * stamina) - 12, 0.01);

    Player runner(world, config, {0, 0, 30}, {250, 0, 0});
    while (!runner.state.onGround()) runner.tick();
    runner.state.stamina = 1;
    runner.tick();
    CHECK_NEAR(runner.speed(), 250 * (1 - 4 * 0.015) * std::pow(1 - 0.19 * 0.985, 0.015 * 70), 0.01);
}
