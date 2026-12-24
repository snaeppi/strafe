#include "check.h"
#include "scene.h"

using namespace test;

TEST(duck_transition_times_and_view) {
    const World world = floorWorld();
    for (const PresetId id : {PresetId::Bhop, PresetId::Surf}) {
        const MoveConfig config = preset(id);
        const auto ticksFor = [&](double seconds) { return int(std::ceil(seconds / double(config.tick) - 1e-3)); };
        Player p = standing(world, config);
        const double ground = p.height();
        CHECK_NEAR(eyeHeight(p.state), 64, 0);
        CHECK_NEAR(playerHull(p.state.duck).max.z, 62, 0);

        p.tick(keys(0, 0, 0, kDuck));
        int ticks = 0;
        float lastEye = 64;
        while (p.state.duck != DuckPhase::Ducked && ticks < 1000) {
            CHECK_NEAR(playerHull(p.state.duck).max.z, 62, 0);
            CHECK(eyeHeight(p.state) <= lastEye);
            lastEye = eyeHeight(p.state);
            p.tick(keys(0, 0, 0, kDuck));
            ++ticks;
        }
        CHECK(ticks == ticksFor(0.4));
        CHECK_NEAR(eyeHeight(p.state), 47, 0);
        CHECK_NEAR(playerHull(p.state.duck).max.z, 45, 0);
        CHECK_NEAR(p.height(), ground, 0);

        p.tick();
        ticks = 0;
        while (p.state.duck != DuckPhase::Standing && ticks < 1000) {
            CHECK_NEAR(playerHull(p.state.duck).max.z, 45, 0);
            p.tick();
            ++ticks;
        }
        CHECK(ticks == ticksFor(0.2));
        CHECK_NEAR(p.height(), ground, 0);
    }
    // Half way in time is half way in height, a quarter is 3/16 - 2/64 of 17.
    Player p = standing(world, preset(PresetId::Bhop));
    p.ticks(11, keys(0, 0, 0, kDuck));
    CHECK_NEAR(eyeHeight(p.state), 64 - 17 * (3.0 / 16 - 2.0 / 64), 0.01);
    p.ticks(10, keys(0, 0, 0, kDuck));
    CHECK_NEAR(eyeHeight(p.state), 55.5, 0.01);
}

// The view `seconds` after the key press or release, if the whole way takes `duration`.
static double eased(double seconds, double duration) {
    const double t = seconds / duration;
    return t * t * (3 - 2 * t);
}

TEST(releasing_duck_early_keeps_the_time_already_spent) {
    const World world = floorWorld();
    Player p = standing(world, preset(PresetId::Bhop));
    p.ticks(11, keys(0, 0, 0, kDuck));  // 0.1 s after the press
    p.tick();
    CHECK_NEAR(playerHull(p.state.duck).max.z, 62, 0);
    CHECK_NEAR(eyeHeight(p.state), 47 + 17 * eased(0.11, 0.2), 0.001);  // the way up is shorter
    p.ticks(8);
    CHECK(p.state.duck != DuckPhase::Standing);
    p.tick();
    CHECK(p.state.duck == DuckPhase::Standing);

    // Down for longer than the way up takes: up at once.
    p.ticks(25, keys(0, 0, 0, kDuck));
    p.tick();
    CHECK(p.state.duck == DuckPhase::Standing);
    CHECK(eyeHeight(p.state) == 64);
}

TEST(pressing_duck_again) {
    const World world = floorWorld();
    // On the way up from a full duck it puts the player down at once.
    Player p = standing(world, preset(PresetId::Bhop));
    p.ticks(60, keys(0, 0, 0, kDuck));
    p.ticks(11);
    CHECK_NEAR(eyeHeight(p.state), 55.5, 0.01);
    p.tick(keys(0, 0, 0, kDuck));
    CHECK(p.state.duck == DuckPhase::Ducked);
    CHECK(eyeHeight(p.state) == 47);

    // After a duck that was given up early it starts the way down from the beginning.
    Player q = standing(world, preset(PresetId::Bhop));
    q.ticks(16, keys(0, 0, 0, kDuck));
    q.tick();
    q.tick(keys(0, 0, 0, kDuck));
    CHECK(eyeHeight(q.state) == 64);
    q.ticks(39, keys(0, 0, 0, kDuck));
    CHECK(q.state.duck == DuckPhase::GoingDown);
    q.tick(keys(0, 0, 0, kDuck));
    CHECK(q.state.duck == DuckPhase::Ducked);
}

TEST(air_duck_pulls_the_feet_up) {
    const World world = floorWorld();
    Player p(world, preset(PresetId::Bhop), {0, 0, 500});
    Player other = p;
    p.tick(keys(0, 0, 0, kDuck));
    other.tick();
    CHECK(p.state.duck == DuckPhase::Ducked);
    CHECK_NEAR(p.height() - other.height(), 8.5, 1e-4);
    p.tick();
    other.tick();
    CHECK(p.state.duck == DuckPhase::Standing);
    CHECK_NEAR(p.height(), other.height(), 1e-4);
}

// Someone who started to duck on the ground and left it before the hull was low.
TEST(standing_up_in_the_air_always_lowers_the_feet) {
    const World world = floorWorld();
    Player p(world, preset(PresetId::Bhop), {0, 0, 500});
    Player other = p;
    p.state.duck = DuckPhase::GoingDown;
    p.state.duckTimer = 0.3f;
    p.tick();
    other.tick();
    CHECK(p.state.duck == DuckPhase::Standing);
    CHECK_NEAR(p.height() - other.height(), -8.5, 1e-4);

    // Too close to the floor for that, the view waits until there is room.
    Player low(world, preset(PresetId::Bhop), {0, 0, 5}, {0, 0, 290});
    low.state.duck = DuckPhase::GoingDown;
    low.state.duckTimer = 0.3f;
    low.state.eye = 60;
    low.tick();
    CHECK(low.state.duck == DuckPhase::RisingBack);
    CHECK(eyeHeight(low.state) == 60);
    const double before = low.height();
    CHECK(before < 8.5);
    low.tick();
    CHECK(low.state.duck == DuckPhase::RisingBack);
    low.tick();
    CHECK(low.state.duck == DuckPhase::Standing);
    CHECK(eyeHeight(low.state) == 64);
    CHECK(low.height() < 8.5);
}

// A standing jump lifts the feet 55.50 units at 100 ticks. Ducking in the air adds 8.5.
TEST(air_duck_clears_higher_boxes) {
    const auto reachesTop = [](float boxHeight, bool duck) {
        const World world = makeWorld([&](MapData& map) {
            addBox(map, {-1000, -1000, -64}, {1000, 1000, 0});
            addBox(map, {60, -100, 0}, {1000, 100, boxHeight});
        });
        Player p = standing(world, preset(PresetId::Bhop));
        p.state.origin.x = 40;
        p.tick(keys(1, 0, 0, kJump));
        for (int i = 0; i < 60; ++i) p.tick(keys(1, 0, 0, duck ? kDuck : 0));
        return p.state.origin.x > 50 && p.height() >= double(boxHeight);
    };
    CHECK(reachesTop(55, false));
    CHECK(!reachesTop(57, false));
    CHECK(reachesTop(63.5f, true));
    CHECK(!reachesTop(65, true));
}

TEST(standing_up_needs_room) {
    const World world = makeWorld([](MapData& map) {
        addBox(map, {-1000, -1000, -64}, {1000, 1000, 0});
        addBox(map, {100, -100, 50}, {300, 100, 80});
    });
    Player p = standing(world, preset(PresetId::Bhop));
    p.ticks(60, keys(0, 0, 0, kDuck));
    while (p.state.origin.x < 150) p.tick(keys(1, 0, 0, kDuck));
    for (int i = 0; i < 100; ++i) {
        p.tick();
        CHECK_NEAR(playerHull(p.state.duck).max.z, 45, 0);
        CHECK_NEAR(p.height() + double(eyeHeight(p.state)), 50 - 12 - 1.0 / 32, 0.001);
    }
    while (p.state.origin.x < 400) p.tick(keys(1, 0));
    CHECK(p.state.duck == DuckPhase::Standing);
    CHECK(eyeHeight(p.state) == 64);

    // Starting to rise in the open and then moving under the ceiling leaves the player ducked.
    Player q = standing(world, preset(PresetId::Bhop));
    q.state.origin.x = 70;
    q.ticks(60, keys(0, 0, 0, kDuck));
    q.state.velocity.x = 250;
    q.tick();
    CHECK(q.state.duck == DuckPhase::GoingUp);
    q.state.origin.x = 200;
    q.ticks(100);
    CHECK_NEAR(playerHull(q.state.duck).max.z, 45, 0);
}

TEST(the_eye_keeps_its_distance_from_a_ceiling) {
    const World world = makeWorld([](MapData& map) {
        addBox(map, {-1000, -1000, -64}, {1000, 1000, 0});
        addBox(map, {100, -100, 70}, {300, 100, 80});
    });
    const auto eyeAt = [&](float x) {
        Player p(world, preset(PresetId::Bhop), {x, 0, 1.0f / 32});
        p.tick();
        return p.height() + double(eyeHeight(p.state));
    };
    CHECK_NEAR(eyeAt(200), 70 - 12 - 1.0 / 32, 0.001);
    CHECK_NEAR(eyeAt(86), 70 - 12 - 1.0 / 32, 0.001);
    CHECK_NEAR(eyeAt(84), 64 + 1.0 / 32, 0.001);
}

TEST(ducking_slows_the_wish_speed_everywhere) {
    const World world = floorWorld();
    const MoveConfig config = preset(PresetId::Stock);
    const auto gain = [&](float height, uint8_t buttons) {
        Player p(world, config, {0, 0, height});
        p.ticks(10);
        const double before = p.speed();
        p.tick(keys(1, 0, 0, buttons));
        return p.speed() - before;
    };
    // From the tick of the key press on, in the air as well as on the ground.
    CHECK_NEAR(gain(0.5f, 0), 5 * 250 * 0.015, 0.001);
    CHECK_NEAR(gain(0.5f, kDuck), 5 * 85 * 0.015, 0.001);
    CHECK_NEAR(gain(500, 0), 30, 0.001);
    CHECK_NEAR(gain(500, kDuck), 10 * 85 * 0.015, 0.001);
}
