#include "check.h"
#include "scene.h"

using namespace test;

namespace {

double radians(double degrees) { return degrees * std::numbers::pi / 180; }

// A ramp that runs along +x and falls away towards +y, turned about z and moved.
struct Ramp {
    double angle = 60;  // degrees from level
    double turn = 0;
    Vec3 offset;
    static constexpr float kLength = 4000, kWidth = 600;  // along the ramp, down the slope

    Vec3 place(Vec3 local) const { return rotateZ(local, turn) + offset; }
    Vec3 toLocal(Vec3 p) const { return rotateZ(p - offset, -turn); }
    Vec3 directionToLocal(Vec3 v) const { return rotateZ(v, -turn); }
    Vec3 surfacePoint(float along, float down) const {
        return {along, float(down * std::cos(radians(angle))), float(-down * std::sin(radians(angle)))};
    }
    double distanceDown(Vec3 local) const {
        return local.y * std::cos(radians(angle)) - local.z * std::sin(radians(angle));
    }
    void addPiece(MapData& map, float along0, float along1, float down0, float down1) const {
        const Vec3 inward{0, float(-64 * std::sin(radians(angle))), float(-64 * std::cos(radians(angle)))};
        std::vector<Vec3> points;
        for (const float along : {along0, along1})
            for (const float down : {down0, down1}) {
                points.push_back(place(surfacePoint(along, down)));
                points.push_back(place(surfacePoint(along, down) + inward));
            }
        addHull(map, points);
    }
    World whole() const {
        return makeWorld([&](MapData& map) { addPiece(map, 0, kLength, 0, kWidth); });
    }
    World split(Random& random) const {
        return makeWorld([&](MapData& map) {
            for (float along = 0; along < kLength;) {
                float next = along + random.in(20, 300);
                if (kLength - next < 20) next = kLength;
                for (float down = 0; down < kWidth;) {
                    float below = down + random.in(60, 600);
                    if (kWidth - below < 20) below = kWidth;
                    addPiece(map, along, next, down, below);
                    down = below;
                }
                along = next;
            }
        });
    }
};

double energy(const PlayerState& s) {
    return 0.5 * double(dot(s.velocity, s.velocity)) + kGravity * double(s.origin.z);
}

struct Ride {
    double worstDistance = 0;  // between the two players
    int stops = 0;             // ticks in which the player on the split ramp lost over 30% of its speed
    int landings = 0;          // the same for the player on the whole ramp
};

// The same ramp twice: as one solid and cut into many.
struct RampPair {
    Ramp ramp;
    World whole, split;

    static Ramp randomRamp(Random& random, bool turned) {
        Ramp r;
        r.angle = random.in(46, 82);
        if (!turned) return r;
        r.turn = random.in(0, 360);
        r.offset = random.point({-4000, -4000, -1000}, {4000, 4000, 1000});
        return r;
    }
    RampPair(Random& random, bool turned)
        : ramp(randomRamp(random, turned)), whole(ramp.whole()), split(ramp.split(random)) {}
};

// Drops a player on each ramp with the same input and compares their paths.
Ride compareRides(Random& random, const RampPair& ramps) {
    const Ramp& ramp = ramps.ramp;
    const MoveConfig config = preset(random.whole(0, 1) ? PresetId::Bhop : PresetId::Surf);
    const float speed = random.in(300, 3000), heading = random.in(-15, 15);
    const Vec3 start = ramp.surfacePoint(40, random.in(50, 300)) + Vec3{0, 20, random.in(16, 60)};
    const Vec3 velocity = rotateZ({speed, 0, 0}, ramp.turn + double(heading));
    Player a(ramps.whole, config, ramp.place(start), velocity), b(ramps.split, config, ramp.place(start), velocity);
    const int side = random.whole(-1, 1);
    const float turning = random.in(-0.3, 0.3);
    float yaw = float(ramp.turn) + heading;

    Ride ride;
    for (int i = 0; i < 250; ++i, yaw += turning) {
        const float speedA = length(a.state.velocity), speedB = length(b.state.velocity);
        a.tick(keys(0, side, yaw));
        b.tick(keys(0, side, yaw));
        const Vec3 local = ramp.toLocal(a.state.origin);
        const double down = ramp.distanceDown(local);
        if (local.x > Ramp::kLength - 60 || local.x < 40 || down > Ramp::kWidth - 60 || down < 30) break;
        ride.worstDistance = std::max(ride.worstDistance, double(length(a.state.origin - b.state.origin)));
        ride.landings += length(a.state.velocity) < 0.7f * speedA;
        ride.stops += length(b.state.velocity) < 0.7f * speedB;
    }
    return ride;
}

}  // namespace

TEST(surfing_without_input_follows_gravity_alone) {
    constexpr double kSetDown = kGravity / 32;  // of about 245000, for being put 1/32 further out
    for (const PresetId id : {PresetId::Stock, PresetId::Bhop, PresetId::Surf}) {
        for (const double angle : {46.0, 50.0, 60.0, 70.0, 80.0}) {
            for (const double turn : {0.0, 33.0}) {
                Ramp ramp;
                ramp.angle = angle;
                ramp.turn = turn;
                const World world = ramp.whole();
                const MoveConfig config = preset(id);
                const double dt = double(config.tick);
                Player p(world, config, ramp.place(ramp.surfacePoint(100, 60) + Vec3{0, 23, 1}),
                         rotateZ({700, 0, 0}, turn));
                while (p.tick().contactCount == 0) {}
                p.ticks(3);

                const Vec3 v0 = ramp.directionToLocal(p.state.velocity), x0 = ramp.toLocal(p.state.origin);
                const double downSpeed0 = v0.y * std::cos(radians(angle)) - v0.z * std::sin(radians(angle));
                double before = energy(p.state);
                const double start = before;
                int ticks = 0;
                while (ramp.distanceDown(ramp.toLocal(p.state.origin)) < 400 && ticks < 200) {
                    p.tick();
                    ++ticks;
                    CHECK(!p.state.onGround());
                    CHECK(energy(p.state) < before + kSetDown);
                    before = energy(p.state);
                }
                CHECK(ticks > 25);
                CHECK_NEAR(energy(p.state), start, kSetDown);
                const Vec3 v = ramp.directionToLocal(p.state.velocity), x = ramp.toLocal(p.state.origin);
                const double time = ticks * dt, pull = kGravity * std::sin(radians(angle));
                CHECK_NEAR(v.x, v0.x, 0.02);
                CHECK_NEAR(x.x - x0.x, v0.x * time, 0.1);
                const double downSpeed = v.y * std::cos(radians(angle)) - v.z * std::sin(radians(angle));
                CHECK_NEAR(downSpeed - downSpeed0, pull * time, 0.1);
                CHECK_NEAR(ramp.distanceDown(x) - ramp.distanceDown(x0),
                           downSpeed0 * time + pull * time * time / 2, 0.2);
            }
        }
    }
}

// Looking along the ramp and holding the key towards it: the ramp turns the push into lift.
TEST(strafing_into_the_ramp_holds_height_and_keeps_speed) {
    for (const double angle : {48.0, 55.0, 65.0}) {
        Ramp ramp;
        ramp.angle = angle;
        const World world = ramp.whole();
        Player p(world, preset(PresetId::Surf), ramp.surfacePoint(40, 300) + Vec3{0, 17, 1}, {1000, 0, 0});
        while (p.tick(keys(0, 1)).contactCount == 0) {}
        const double height = p.height();
        for (int i = 0; i < 100; ++i) {
            const TickEvents e = p.tick(keys(0, 1));
            CHECK(e.contactCount > 0);
            CHECK(!p.state.onGround());
        }
        CHECK_NEAR(p.state.velocity.x, 1000, 0.01);
        CHECK(p.height() > height);
    }
}

TEST(a_ramp_split_into_many_solids_surfs_like_one) {
    Random random(21);
    for (int i = 0; i < 150; ++i) {
        const RampPair ramps(random, false);
        for (int k = 0; k < 10; ++k) {
            const Ride ride = compareRides(random, ramps);
            CHECK(ride.worstDistance < 0.1);
            CHECK(ride.stops == ride.landings);
        }
    }
    // Turned ramps have corners rounded to single precision, so their pieces are only nearly flush.
    // Reporting the plane whose margin is entered last would stop one ride in sixteen dead on these.
    int apart = 0;
    for (int i = 0; i < 150; ++i) {
        const RampPair ramps(random, true);
        for (int k = 0; k < 10; ++k) {
            const Ride ride = compareRides(random, ramps);
            apart += ride.worstDistance > 0.1;
            CHECK(ride.worstDistance < 5);
            CHECK(ride.stops == ride.landings);
        }
    }
    // About 1 in 600 takes a slightly different path, and none loses speed.
    CHECK(apart <= 6);
}

// Corners rounded to single precision far from the origin leave steps of this size between pieces.
TEST(tiny_lips_do_not_slow_a_surfer) {
    Random random(25);
    int slowed = 0;
    for (int ride = 0; ride < 1000; ++ride) {
        Ramp ramp;
        ramp.angle = random.in(47, 80);
        ramp.turn = random.in(0, 360);
        const double tilt = radians(ramp.angle);
        const Vec3 outward = rotateZ({0, float(std::sin(tilt)), float(std::cos(tilt))}, ramp.turn);
        const World world = makeWorld([&](MapData& map) {
            for (float along = 0; along < Ramp::kLength;) {
                const float next = along + random.in(30, 300);
                Ramp piece = ramp;
                piece.offset = outward * random.in(-0.0025, 0.0025);
                piece.addPiece(map, along, next, 0, Ramp::kWidth);
                along = next;
            }
        });
        const double speed = double(random.in(300, 2000));
        Player p(world, preset(ride % 2 ? PresetId::Bhop : PresetId::Surf),
                 ramp.place(ramp.surfacePoint(40, 100) + Vec3{0, 23, 1}), rotateZ({float(speed), 0, 0}, ramp.turn));
        p.ticks(120, keys(0, 1, float(ramp.turn)));
        const double along = double(ramp.directionToLocal(p.state.velocity).x);
        CHECK(along > 0.95 * speed);
        slowed += along < 0.999 * speed;
    }
    CHECK(slowed <= 5);
}

TEST(sliding_down_a_groove_between_two_ramps) {
    const World world = makeWorld([](MapData& map) {
        for (const float side : {-1.0f, 1.0f}) {
            std::vector<Vec3> ramp;
            for (const float x : {0.0f, 4000.0f}) {
                ramp.push_back({x, 0, 0});
                ramp.push_back({x, side * 200, 300});
                ramp.push_back({x, side * 200, -50});
                ramp.push_back({x, 0, -50});
            }
            addHull(map, ramp);
        }
    });
    Player p(world, preset(PresetId::Surf), {40, 0, 40}, {900, 0, 0});
    p.ticks(200);
    CHECK(!p.state.onGround());
    CHECK_NEAR(p.state.origin.x, 40 + 200 * 0.015 * 900, 0.5);
    CHECK_NEAR(p.state.velocity.x, 900, 0.01);
    CHECK_NEAR(p.height(), 24, 0.2);  // where the hull is as wide as the groove
}

TEST(running_over_split_ground_is_like_running_over_one_floor) {
    Random random(23);
    for (int i = 0; i < 60; ++i) {
        const double slope = random.whole(0, 1) ? 0 : random.in(2, 40);
        const Vec3 along{float(std::cos(radians(slope))), 0, float(std::sin(radians(slope)))};
        const Vec3 down = Vec3{along.z, 0, -along.x} * 32;
        const auto addSlab = [&](MapData& map, float x0, float x1, float y0, float y1) {
            std::vector<Vec3> points;
            for (const float x : {x0, x1})
                for (const float y : {y0, y1})
                    for (const Vec3 depth : {Vec3{}, down}) points.push_back(along * x + Vec3{0, y, 0} + depth);
            addHull(map, points);
        };
        const World whole = makeWorld([&](MapData& map) { addSlab(map, -1200, 1200, -1200, 1200); });
        const World split = makeWorld([&](MapData& map) {
            for (float x = -1200; x < 1200;) {
                const float nextX = std::min(1200.0f, x + random.in(16, 300));
                for (float y = -1200; y < 1200;) {
                    const float nextY = std::min(1200.0f, y + random.in(16, 300));
                    addSlab(map, x, nextX, y, nextY);
                    y = nextY;
                }
                x = nextX;
            }
        });
        const MoveConfig config = preset(random.whole(0, 1) ? PresetId::Bhop : PresetId::Stock);
        const Vec3 start{0, 0, float(17 * std::tan(radians(slope))) + 1};
        Player a(whole, config, start), b(split, config, start);
        float yaw = random.in(0, 360);
        for (int t = 0; t < 300; ++t) {
            yaw += random.in(-4, 4);
            const Command command = keys(1, random.whole(-1, 1), yaw, t % 100 > 90 ? kJump : 0);
            a.tick(command);
            b.tick(command);
            CHECK(a.state.onGround() == b.state.onGround());
        }
        CHECK(length(a.state.origin - b.state.origin) < 0.1f);
        CHECK(length(a.state.velocity - b.state.velocity) < 0.1f);
    }
}

TEST(sliding_along_a_split_wall_never_catches) {
    Random random(24);
    for (int i = 0; i < 100; ++i) {
        const double turn = random.in(0, 360);
        const World world = makeWorld([&](MapData& map) {
            addBox(map, {-3000, -3000, -64}, {3000, 3000, 0});
            for (float x = -100; x < 1500;) {
                const float next = x + random.in(10, 200);
                std::vector<Vec3> points;
                for (const float px : {x, next})
                    for (const float py : {0.0f, 40.0f})
                        for (const float pz : {0.0f, 200.0f}) points.push_back(rotateZ({px, py, pz}, turn));
                addHull(map, points);
                x = next;
            }
        });
        Player p(world, preset(PresetId::Bhop), rotateZ({0, -30, 1}, turn), rotateZ({600, 0, 0}, turn));
        const uint8_t hop = random.whole(0, 1) ? kJump : 0;
        for (int t = 0; t < 200; ++t) {
            const double before = rotateZ(p.state.velocity, -turn).x;
            p.tick(keys(0, -1, float(turn), hop));
            const double after = rotateZ(p.state.velocity, -turn).x;
            CHECK(after > before - std::max(before * 0.0401, 3.001));  // friction and nothing else
        }
    }
}
