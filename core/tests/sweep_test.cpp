#include "check.h"
#include "reference.h"
#include "scene.h"

using namespace test;

namespace {

constexpr double kMargin = 1.0 / 32;
constexpr double kPlaneRounding = 0.01;  // single precision planes of a sliver 5000 units out

std::vector<Vec3> randomPoints(Random& random, Vec3 centre, float size) {
    std::vector<Vec3> points(size_t(random.whole(5, 10)));
    const Vec3 half{random.in(2, size), random.in(2, size), random.in(2, size)};
    for (Vec3& p : points) p = centre + random.point(-half, half);
    return points;
}
Aabb randomHull(Random& random) {
    switch (random.whole(0, 3)) {
        case 0: return playerHull(DuckPhase::Standing);
        case 1: return playerHull(DuckPhase::Ducked);
        case 2: return {{0, -16, 0}, {16, 0, 62}};
        default: return {random.point({-20, -20, -20}, {-0.5, -0.5, -0.5}), random.point({0.5, 0.5, 0.5}, {20, 20, 20})};
    }
}

// The first moment of overlap, by walking the path and then bisecting. -1 if there is none. Moving
// by some distance cannot close a gap wider than it, so wide gaps are crossed in one stride.
double firstOverlap(const ReferenceSolid& solid, const Aabb& hull, Vec3 a, Vec3 b, double& deepest) {
    const double distance = double(length(b - a));
    const auto depthAt = [&](double t) {
        return solid.depth(hull, double(a.x) + (double(b.x) - double(a.x)) * t,
                           double(a.y) + (double(b.y) - double(a.y)) * t,
                           double(a.z) + (double(b.z) - double(a.z)) * t);
    };
    deepest = -1e30;
    double before = 0, t = 0;
    while (true) {
        const double depth = depthAt(t);
        deepest = std::max(deepest, depth);
        if (depth > 0) {
            for (int k = 0; k < 40; ++k) (depthAt((before + t) / 2) > 0 ? t : before) = (before + t) / 2;
            return t;
        }
        if (t >= 1) return -1;
        before = t;
        t = std::min(1.0, t + std::max(-depth, 1.0 / 128) / distance);
    }
}

}  // namespace

TEST(sweep_agrees_with_a_slow_reference) {
    Random random(11);
    int hits = 0, misses = 0, inside = 0;
    for (int i = 0; i < 5000; ++i) {
        const Vec3 centre = random.point({-3000, -3000, -3000}, {3000, 3000, 3000});
        const std::vector<Vec3> points = randomPoints(random, centre, 120);
        const World world = makeWorld([&](MapData& map) { addHull(map, points); });
        const ReferenceSolid reference(points);
        for (int k = 0; k < 4; ++k) {
            const Aabb hull = randomHull(random);
            const Vec3 a = centre + random.point({-150, -150, -150}, {150, 150, 150});
            const Vec3 b = random.whole(0, 3) ? centre + random.point({-150, -150, -150}, {150, 150, 150})
                                              : a + random.point({-1, -1, -1}, {1, 1, 1});
            const Trace t = world.sweep(hull, a, b);
            const double startDepth = reference.depth(hull, a);
            if (std::abs(startDepth) < 0.002) continue;  // too close to call in single precision
            CHECK(t.startSolid == (startDepth > 0));
            if (startDepth > 0) {
                ++inside;
                CHECK(t.allSolid == (reference.depth(hull, b) > 0));
                continue;
            }
            double deepest;
            const double expected = firstOverlap(reference, hull, a, b, deepest);
            if (expected >= 0) {
                ++hits;
                // The box stops 1/32 outside the solid, before the surface it was going to meet.
                CHECK(t.hit());
                const double approach = -double(dot(t.normal, b - a));
                CHECK(approach > 0);
                const double left = (expected - double(t.fraction)) * approach;
                CHECK(left > 0);
                CHECK(left < kMargin + kPlaneRounding);
                if (t.fraction > 0) CHECK_NEAR(-reference.depth(hull, t.end), kMargin, kPlaneRounding);
                CHECK_NEAR(length(t.normal), 1, 1e-5);
            } else if (t.hit()) {
                CHECK(deepest > -4 * kMargin);  // only a near miss may count
            } else {
                ++misses;
                CHECK(t.end == b);
                CHECK(t.fraction == 1);
            }
        }
    }
    CHECK(hits > 3000);
    CHECK(misses > 10000);
    CHECK(inside > 500);
}

TEST(sweep_through_many_solids_is_the_nearest_of_each) {
    Random random(12);
    std::vector<World> alone;
    MapData map;
    for (int i = 0; i < 300; ++i) {
        const std::vector<Vec3> points = randomPoints(random, random.point({-350, -350, -350}, {350, 350, 350}), 60);
        addHull(map, points);
        alone.push_back(makeWorld([&](MapData& m) { addHull(m, points); }));
    }
    const World all(map);
    int hits = 0;
    for (int i = 0; i < 4000; ++i) {
        const Aabb hull = randomHull(random);
        const Vec3 a = random.point({-400, -400, -400}, {400, 400, 400});
        const Vec3 b = a + random.point({-90, -90, -90}, {90, 90, 90});
        Trace nearest;
        bool startSolid = false, allSolid = false;
        for (const World& world : alone) {
            const Trace t = world.sweep(hull, a, b);
            if (t.fraction < nearest.fraction) nearest = t;
            startSolid |= t.startSolid;
            allSolid |= t.allSolid;
        }
        const Trace t = all.sweep(hull, a, b);
        CHECK(t.allSolid == allSolid);
        hits += t.hit();
        if (allSolid) continue;
        CHECK(t.startSolid == startSolid);
        CHECK(t.fraction == nearest.fraction);
        CHECK(t.normal == nearest.normal);
    }
    CHECK(hits > 1000);
}

// The box may come down anywhere around the line where two flush solids meet. The cut must neither
// stop it any earlier nor let it through.
TEST(a_seam_neither_catches_nor_leaks) {
    Random random(14);
    const Aabb hull = playerHull(DuckPhase::Standing);
    for (int i = 0; i < 20000; ++i) {
        const float angle = random.in(0, 80) * std::numbers::pi_v<float> / 180;
        const Vec3 along{std::cos(angle), 0, -std::sin(angle)}, normal{std::sin(angle), 0, std::cos(angle)};
        const auto slab = [&](MapData& map, float from, float to) {
            std::vector<Vec3> points;
            for (const float a : {from, to})
                for (const float y : {-200.0f, 200.0f})
                    for (const float depth : {0.0f, 30.0f}) points.push_back(along * a + Vec3{0, y, 0} - normal * depth);
            addHull(map, points);
        };
        const World whole = makeWorld([&](MapData& map) { slab(map, -200, 200); });
        const World split = makeWorld([&](MapData& map) { slab(map, -200, 0), slab(map, 0, 200); });
        const Vec3 seam = Vec3{16, 0, 0} + along * random.in(-0.1, 0.1);
        const Vec3 away = normal * random.in(0.04, 2) + along * random.in(-20, 20) + Vec3{0, random.in(-20, 20), 0};
        const Trace one = whole.sweep(hull, seam + away, seam - away), two = split.sweep(hull, seam + away, seam - away);
        CHECK(one.hit() && two.hit());
        CHECK(two.fraction >= one.fraction - 1e-5f);
        CHECK(two.fraction < 0.5f);  // where the box would touch
    }
}

TEST(identical_solids_report_the_first) {
    const World world = makeWorld([](MapData& map) {
        for (int i = 0; i < 9; ++i) addBox(map, {-100, -100, -10}, {100, 100, 0});
    });
    CHECK(world.sweep(playerHull(DuckPhase::Standing), {0, 0, 5}, {0, 0, -5}).brush == 0);
}

TEST(sweep_edge_cases) {
    const World world = makeWorld([](MapData& map) { addBox(map, {-100, -100, -10}, {100, 100, 0}); });
    const Aabb hull = playerHull(DuckPhase::Standing);
    // Falling 10 units from 5 above: contact is at 5 - 1/32.
    Trace t = world.sweep(hull, {0, 0, 5}, {0, 0, -5});
    CHECK_NEAR(t.fraction, (5 - kMargin) / 10, 1e-6);
    CHECK_NEAR(t.end.z, kMargin, 1e-5);
    CHECK(t.normal == (Vec3{0, 0, 1}));
    // Ending within 1/32 of the surface without reaching it is no hit.
    CHECK(!world.sweep(hull, {0, 0, 5}, {0, 0, 0.01f}).hit());
    // Sliding along the surface and moving away from it are free, however close.
    CHECK(!world.sweep(hull, {0, 0, 0.001f}, {50, 0, 0.001f}).hit());
    CHECK(!world.sweep(hull, {0, 0, 0}, {50, 0, 0}).hit());
    CHECK(!world.sweep(hull, {0, 0, 0}, {0, 0, 20}).hit());
    // Closer than the margin and pressing in: no move.
    t = world.sweep(hull, {0, 0, 0.01f}, {0, 0, -1});
    CHECK(t.hit() && t.fraction == 0);
    // Not moving at all.
    CHECK(!world.sweep(hull, {0, 0, 1}, {0, 0, 1}).hit());
    t = world.sweep(hull, {0, 0, -5}, {0, 0, -5});
    CHECK(t.startSolid && t.allSolid && t.hit() && t.fraction == 0);
    // Leaving a solid is allowed.
    t = world.sweep(hull, {0, 0, -5}, {0, 0, 5});
    CHECK(t.startSolid && !t.allSolid && !t.hit());
    CHECK(!World(MapData{}).sweep(hull, {0, 0, 5}, {0, 0, -5}).hit());
}

TEST(volume_overlap_is_exact) {
    Random random(13);
    int inside = 0;
    for (int i = 0; i < 2000; ++i) {
        const std::vector<Vec3> points = randomPoints(random, {}, 100);
        MapData map;
        addHull(map, points);
        map.volumes.push_back({map.brushes[0].firstPlane, map.brushes[0].planeCount, 0, 0, {}, {0}});
        map.brushes.clear();
        const World world(std::move(map));
        const ReferenceSolid reference(points);
        for (int k = 0; k < 10; ++k) {
            const Aabb hull = playerHull(DuckPhase::Standing);
            const Vec3 origin = random.point({-120, -120, -150}, {120, 120, 100});
            const double depth = reference.depth(hull, origin);
            if (std::abs(depth) < 0.001) continue;
            CHECK(world.overlaps(world.data().volumes[0], hull, origin) == (depth > 0));
            const bmap::Volume copy = world.data().volumes[0];
            CHECK(world.overlaps(copy, hull, origin) == (depth > 0));
            inside += depth > 0;
        }
    }
    CHECK(inside > 1000);
}
