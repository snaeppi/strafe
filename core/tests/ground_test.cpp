#include "check.h"
#include "scene.h"

using namespace test;

TEST(run_up_and_stop) {
    const World world = floorWorld();
    for (const PresetId id : {PresetId::Stock, PresetId::Bhop}) {
        const MoveConfig config = preset(id);
        const double dt = double(config.tick);
        Player p = standing(world, config);
        // Friction first, then acceleration: 5 * 250 * dt a tick, capped at 250.
        double expected = 0;
        for (int i = 0; i < 200; ++i) {
            p.tick(keys(1, 0));
            expected -= std::min(expected, std::max(expected, 75.0) * 4 * dt);
            expected = std::min(expected + 5 * 250 * dt, 250.0);
            CHECK_NEAR(p.speed(), expected, 0.002);
        }
        CHECK_NEAR(p.speed(), 250, 0.0001);
        // Exponential above the stop speed of 75, then a fixed 300 units per second.
        int ticks = 0;
        while (250 * std::pow(1 - 4 * dt, ticks + 1) > 75) {
            p.tick();
            ++ticks;
            CHECK_NEAR(p.speed(), 250 * std::pow(1 - 4 * dt, ticks), 0.01);
        }
        p.tick();
        const double slow = p.speed();
        CHECK(slow < 75);
        p.tick();
        CHECK_NEAR(slow - p.speed(), 300 * dt, 0.001);
        p.ticks(40);
        CHECK(p.speed() == 0);
    }
}

TEST(top_speeds) {
    const World world = floorWorld();
    const MoveConfig config = preset(PresetId::Bhop);
    const auto topSpeed = [&](int forward, int side, uint8_t buttons) {
        Player p = standing(world, config);
        p.ticks(300, keys(forward, side, 33, buttons));
        return p.speed();
    };
    CHECK_NEAR(topSpeed(1, 0, 0), 250, 0.001);
    CHECK_NEAR(topSpeed(1, 1, 0), 250, 0.001);
    CHECK_NEAR(topSpeed(-1, 0, 0), 250, 0.001);
    CHECK_NEAR(topSpeed(1, 0, kWalk), 130, 0.001);
    CHECK_NEAR(topSpeed(1, 0, kDuck), 85, 0.001);
    CHECK_NEAR(topSpeed(1, -1, kDuck), 85, 0.001);
}

TEST(direction_keys_follow_the_view) {
    const World world = floorWorld();
    struct { int forward, side; float yaw; double x, y; } const examples[] = {
        {1, 0, 0, 1, 0}, {1, 0, 90, 0, 1}, {0, 1, 0, 0, -1}, {0, -1, 0, 0, 1}, {-1, 0, 90, 0, -1},
    };
    for (const auto& e : examples) {
        Player p = standing(world, preset(PresetId::Bhop));
        p.ticks(100, keys(e.forward, e.side, e.yaw));
        CHECK_NEAR(p.state.velocity.x, 250 * e.x, 0.01);
        CHECK_NEAR(p.state.velocity.y, 250 * e.y, 0.01);
    }
}

TEST(steps_up_to_18_climb) {
    for (const PresetId id : {PresetId::Bhop, PresetId::Surf}) {
        for (const float height : {4.0f, 16.0f, 18.0f, 19.0f, 24.0f}) {
            const World world = makeWorld([&](MapData& map) {
                addBox(map, {-1000, -1000, -64}, {1000, 1000, 0});
                addBox(map, {100, -1000, 0}, {1000, 1000, height});
            });
            Player p = standing(world, preset(id));
            p.ticks(200, keys(1, 0));
            if (height <= 18) {
                CHECK(p.state.origin.x > 200);
                CHECK_NEAR(p.height(), height, 0.05);
                CHECK_NEAR(p.speed(), 250, 0.001);
            } else {
                CHECK_NEAR(p.state.origin.x, 100 - 16, 0.05);
                CHECK_NEAR(p.height(), 0, 0.05);
            }
        }
    }
}

TEST(stairs_do_not_slow_a_runner) {
    const World world = makeWorld([](MapData& map) {
        addBox(map, {-1000, -500, -64}, {100, 500, 0});
        for (int i = 0; i < 20; ++i) addBox(map, {100 + 32.0f * float(i), -500, -64}, {132 + 32.0f * float(i), 500, 12.0f * float(i + 1)});
    });
    Player p = standing(world, preset(PresetId::Bhop));
    p.ticks(100, keys(1, 0));
    const float x = p.state.origin.x;
    p.ticks(150, keys(1, 0));
    CHECK_NEAR(p.state.origin.x - x, 375, 0.5);
    // And back down without leaving the ground.
    for (int i = 0; i < 150; ++i) {
        p.tick(keys(-1, 0));
        CHECK(p.state.onGround());
    }
}

// A slope of the given angle from (0, 0) up along +x, level ground around it.
static World slopeWorld(double degrees) {
    const float rise = float(600 * std::tan(degrees * std::numbers::pi / 180));
    return makeWorld([&](MapData& map) {
        const Vec3 wedge[] = {{0, -500, 0}, {600, -500, 0}, {600, -500, rise}, {0, 500, 0}, {600, 500, 0}, {600, 500, rise}};
        addHull(map, wedge);
        addBox(map, {600, -500, -64}, {1200, 500, rise});
        addBox(map, {-1000, -500, -64}, {1200, 500, 0});
    });
}

TEST(slopes) {
    for (const double degrees : {5.0, 15.0, 30.0, 44.0, 45.5}) {
        const World world = slopeWorld(degrees);
        const double slope = std::tan(degrees * std::numbers::pi / 180);
        Player p = standing(world, preset(PresetId::Bhop));
        while (p.state.origin.x < 700) {
            const float x = p.state.origin.x;
            p.tick(keys(1, 0));
            CHECK(p.state.onGround());
            CHECK(p.state.origin.x > x);
            if (test::failures) return;
        }
        // Down again: always glued to the surface, at full horizontal speed.
        while (p.state.origin.x > -30) {
            p.tick(keys(-1, 0));
            CHECK(p.state.onGround());
            const double under = std::clamp((double(p.state.origin.x) + 16) * slope, 0.0, 600 * slope);
            CHECK_NEAR(p.height(), under, 0.05 / std::cos(degrees * std::numbers::pi / 180) + 0.02);
            if (test::failures) return;
        }
        CHECK_NEAR(p.speed(), 250, 0.01);
    }
    // 45.573 degrees is where the normal's z drops below 0.7.
    Player steep(slopeWorld(46), preset(PresetId::Bhop), {300, 0, 400});
    const World tooSteep = slopeWorld(46);
    Player sliding(tooSteep, preset(PresetId::Bhop), {300, 0, 400});
    for (int i = 0; i < 60; ++i) {
        sliding.tick();
        CHECK(!sliding.state.onGround());
    }
    CHECK(sliding.state.velocity.x < -100);
}

TEST(only_a_fast_rise_leaves_the_ground) {
    const World world = floorWorld();
    const auto groundedAfter = [&](float rise, bool grounded) {
        Player p = standing(world, preset(PresetId::Bhop));
        if (!grounded) p.state.groundBrush = kNoBrush;
        p.state.velocity.z = rise;
        p.tick();
        return p.state.onGround();
    };
    CHECK(groundedAfter(240, true));
    CHECK(!groundedAfter(260, true));
    // Gravity takes 4 u/s before the check against 140.
    CHECK(groundedAfter(143, false));
    CHECK(!groundedAfter(145, false));
}

TEST(fast_runners_fly_off_slopes) {
    const World world = slopeWorld(30);
    const auto runAt = [&](float speed) {
        Player p(world, preset(PresetId::Bhop), {300, 0, float(316 * std::tan(std::numbers::pi / 6)) + 1});
        p.ticks(5);
        CHECK(p.state.onGround());
        p.state.velocity = {speed, 0, 0};
        p.tick(keys(1, 0));
        return p;
    };
    // Up the slope with a rise of v * sin(30) * cos(30), which has to beat 140.
    CHECK(runAt(250).state.onGround());
    const Player fast = runAt(600);
    CHECK(!fast.state.onGround());
    CHECK_NEAR(fast.state.velocity.z, 600 * 0.96 * 0.433 - 4, 1);
}

TEST(steep_slopes_are_not_climbed_like_steps) {
    const World world = slopeWorld(60);
    Player p(world, preset(PresetId::Bhop), {-200, 0, 1});
    double highest = 0;
    for (int i = 0; i < 300; ++i) {
        p.tick(keys(1, 0));
        highest = std::max(highest, p.height());
    }
    // Pressing into the slope in the air lifts a player a little. Steps would add 4 units a tick.
    CHECK(highest < 60);
}

// Under a low ceiling, sliding along a wall. The step up that is tried every tick fits, but then a
// beam is in its way that the player at floor level passes under.
TEST(a_failed_step_up_does_not_stop_the_slide_below_it) {
    const World world = makeWorld([](MapData& map) {
        addBox(map, {-1000, -1000, -64}, {1000, 1000, 0});
        const Vec3 wall[] = {{-500, 50, 0}, {500, 0, 0}, {500, 100, 0}, {-500, 50, 200}, {500, 0, 200}, {500, 100, 200}};
        addHull(map, wall);
        addBox(map, {0, -1000, 66}, {300, 1000, 200});
        addBox(map, {150, -1000, 64}, {160, 1000, 66});
    });
    Player p(world, preset(PresetId::Bhop), {-100, 0, 1});
    p.ticks(80, keys(1, 0, 30));
    CHECK(p.state.origin.x < 134);
    while (p.state.origin.x < 200) {
        p.tick(keys(1, 0, 30));
        CHECK(p.speed() > 200);
        if (p.speed() < 1) return;
    }
}

// The whole hull rests on a ramp too steep to stand on. The floor it also meets is under one quarter.
TEST(ground_under_one_quarter_of_the_hull_counts) {
    for (const double turn : {0.0, 90.0, 180.0, 270.0}) {
        for (const bool floor : {true, false}) {
            const World world = makeWorld([&](MapData& map) {
                const Vec3 down = normalize(Vec3{1, 1, -2.5f}), across = normalize(Vec3{1, -1, 0});
                const Vec3 inward = normalize(Vec3{-1, -1, -0.8f}) * 32;
                std::vector<Vec3> ramp;
                for (const float a : {-100.0f, 100.0f})
                    for (const float d : {-100.0f, 5.0f})
                        for (const Vec3 depth : {Vec3{}, inward})
                            ramp.push_back(rotateZ(Vec3{-16, -16, 0} + across * a + down * d + depth, turn));
                addHull(map, ramp);
                const Vec3 a = rotateZ({4, 4, 0}, turn), b = rotateZ({30, 30, 0}, turn);
                if (floor) addBox(map, min(a, b) - Vec3{0, 0, 10}, max(a, b) - Vec3{0, 0, 1});
            });
            Player p(world, preset(PresetId::Bhop), {0, 0, 0.1f});
            p.tick();
            CHECK(p.state.onGround() == floor);
        }
    }
}

TEST(ceilings_stop_the_rise_only) {
    const World world = makeWorld([](MapData& map) {
        addBox(map, {-1000, -1000, -64}, {1000, 1000, 0});
        addBox(map, {-1000, -1000, 80}, {1000, 1000, 100});
    });
    Player p = standing(world, preset(PresetId::Bhop));
    p.ticks(100, keys(1, 0));
    p.tick(keys(1, 0, 0, kJump));
    double apex = 0;
    int ticks = 1;
    while (!p.state.onGround() && ticks < 200) {
        p.tick(keys(1, 0));
        ++ticks;
        apex = std::max(apex, p.height());
        CHECK_NEAR(p.speed(), 250, 0.01);
    }
    CHECK_NEAR(apex, 80 - 62, 0.07);
    CHECK(ticks < 74 / 2);
}

// Two walls meeting at a random angle, turned about z. Pushing into the corner has to end in rest, or
// the view would tremble. In a few corners the 1/32 offsets keep the player moving by a hair.
TEST(corners_hold_still) {
    Random random(31);
    int rests = 0, restless = 0;
    for (int i = 0; i < 400; ++i) {
        const double half = random.in(10, 80), turn = random.in(0, 360);
        const World world = makeWorld([&](MapData& map) {
            addBox(map, {-1000, -1000, -64}, {1000, 1000, 0});
            for (const double side : {-half, half}) {
                std::vector<Vec3> wall;
                for (const float along : {-300.0f, 0.0f})
                    for (const float out : {0.0f, 40.0f})
                        for (const float z : {0.0f, 200.0f})
                            wall.push_back(rotateZ({along, side > 0 ? out : -out, z}, turn - side));
                addHull(map, wall);
            }
        });
        Player p(world, preset(random.whole(0, 1) ? PresetId::Bhop : PresetId::Surf), rotateZ({-90, 0, 1}, turn));
        const Command push = keys(1, 0, float(turn) + random.in(-0.7, 0.7) * float(90 - half));
        p.ticks(600, push);
        if (p.speed() > 0) continue;
        ++rests;
        const Vec3 rest = p.state.origin;
        float furthest = 0;
        for (int k = 0; k < 20; ++k) {
            p.tick(push);
            furthest = std::max(furthest, length(p.state.origin - rest));
        }
        restless += furthest > 0;
        CHECK(furthest < 0.2f);
    }
    CHECK(rests > 200);
    CHECK(restless < rests / 20);
}

TEST(walls_are_slid_along) {
    const World world = makeWorld([](MapData& map) {
        addBox(map, {-1000, -1000, -64}, {1000, 1000, 0});
        addBox(map, {-1000, 50, 0}, {1000, 100, 200});
    });
    Player p = standing(world, preset(PresetId::Bhop));
    p.ticks(200, keys(1, 0, 30));
    // The wall takes the sideways part. What remains is where friction balances acceleration:
    // v = 0.96 v + 12.5 cos(30), below the cap of 250 cos(30) on speed along the wish direction.
    // It is met again every few ticks, when the player has come 1/32 closer.
    CHECK(std::abs(p.state.velocity.y) < 2 * 12.5f);
    CHECK(p.state.velocity.x > 215);
    CHECK(p.state.onGround());
}
