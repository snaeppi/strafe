#include "check.h"
#include "reference.h"
#include "scene.h"

using namespace test;

namespace {

std::vector<Vec3> boxCorners(Vec3 lo, Vec3 hi) {
    std::vector<Vec3> corners;
    for (const float x : {lo.x, hi.x})
        for (const float y : {lo.y, hi.y})
            for (const float z : {lo.z, hi.z}) corners.push_back({x, y, z});
    return corners;
}

// A closed room 1200 units wide, full of boxes, wedges and splinters.
struct Clutter {
    MapData map;
    std::vector<ReferenceSolid> solids;

    void add(const std::vector<Vec3>& points) {
        addHull(map, points);
        solids.emplace_back(points);
    }
    explicit Clutter(Random& random) {
        constexpr float kHalf = 600, kWall = 1;  // walls much thinner than one tick of movement
        for (const float side : {-kHalf, kHalf}) {
            const auto wall = [&](Vec3 size) {
                const Vec3 centre = size * (side / kHalf);
                const Vec3 half{size.x > 0 ? kWall : kHalf, size.y > 0 ? kWall : kHalf, size.z > 0 ? kWall : kHalf};
                add(boxCorners(centre - half, centre + half));
            };
            wall({kHalf, 0, 0});
            wall({0, kHalf, 0});
            wall({0, 0, kHalf});
        }
        for (int i = 0; i < 90; ++i) {
            const Vec3 centre = random.point({-560, -560, -600}, {560, 560, 400});
            const Vec3 half = random.point({4, 4, 4}, {120, 120, 60});
            std::vector<Vec3> points = boxCorners(-half, half);
            if (random.whole(0, 2) == 0) points.resize(size_t(random.whole(5, 7)));  // cut to a wedge
            const double turn = random.whole(0, 1) ? 0 : random.in(0, 360);
            for (Vec3& p : points) p = centre + rotateZ(p, turn);
            add(points);
        }
    }
    double depth(const Aabb& hull, Vec3 origin) const {
        double deepest = -1e30;
        for (const ReferenceSolid& s : solids) deepest = std::max(deepest, s.depth(hull, origin));
        return deepest;
    }
};

Command randomCommand(Random& random, const Command& last) {
    Command c = last;
    c.yaw += random.in(-8, 8);
    if (random.whole(0, 9) == 0) c.forward = int8_t(random.whole(-1, 1));
    if (random.whole(0, 9) == 0) c.side = int8_t(random.whole(-1, 1));
    if (random.whole(0, 9) == 0) c.buttons = uint8_t(random.whole(0, 7));
    return c;
}

}  // namespace

TEST(random_play_stays_out_of_solids_and_inside_the_room) {
    Random random(31);
    for (int room = 0; room < 12; ++room) {
        const Clutter clutter(random);
        const World world(clutter.map);
        for (int run = 0; run < 12; ++run) {
            const MoveConfig config = preset(PresetId(random.whole(0, 2)));
            Vec3 start;
            do start = random.point({-580, -580, -590}, {580, 580, 500});
            while (clutter.depth(playerHull(DuckPhase::Standing), start) > -0.05);
            Player p(world, config, start, random.point({-3500, -3500, -3500}, {3500, 3500, 3500}));
            Player twin = p;
            Command command = keys(1, 0, random.in(0, 360));
            for (int i = 0; i < 400; ++i) {
                command = randomCommand(random, command);
                if (random.whole(0, 60) == 0)
                    p.state.velocity = twin.state.velocity = random.point({-3500, -3500, -3500}, {3500, 3500, 3500});
                p.tick(command);
                twin.tick(command);
                CHECK(p.state == twin.state);
                const Vec3 o = p.state.origin;
                CHECK(std::isfinite(dot(p.state.velocity, p.state.velocity)));
                CHECK(std::max({std::abs(o.x), std::abs(o.y), std::abs(o.z)}) < 600);
                CHECK(clutter.depth(playerHull(p.state.duck), o) < 0.002);
            }
        }
    }
}

// Nobody comes to rest in mid-air: with no input a player ends up standing or sliding downwards.
TEST(players_do_not_hang_in_the_air) {
    Random random(32);
    for (int room = 0; room < 6; ++room) {
        const Clutter clutter(random);
        const World world(clutter.map);
        for (int run = 0; run < 20; ++run) {
            Vec3 start;
            do start = random.point({-580, -580, -590}, {580, 580, 500});
            while (clutter.depth(playerHull(DuckPhase::Standing), start) > -0.05);
            Player p(world, preset(PresetId::Surf), start, random.point({-900, -900, -900}, {900, 900, 900}));
            p.ticks(1000);
            const float height = p.state.origin.z;
            p.ticks(20);
            CHECK(p.state.onGround() || p.state.origin.z < height - 0.5f);
        }
    }
}
