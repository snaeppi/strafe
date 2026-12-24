// Solves small maps and checks the runs the way the game and a map author would see them.
#include <filesystem>
#include <fstream>

#include "check.h"
#include "obstacle.h"
#include "pitch.h"
#include "report.h"
#include "scene.h"
#include "search.h"

using namespace bhop;
using namespace bhop::bot;

namespace {

Course loadCourse(const std::string& folder) {
    std::string error;
    std::optional<MapData> map = loadMap(folder + "/map.bmap", error);
    std::optional<Route> route;
    if (map) route = loadRoute(folder + "/route.txt", error);
    if (!route) {
        std::printf("%s\n", error.c_str());
        std::exit(1);
    }
    return Course(std::move(*map), std::move(*route));
}
Course testCourse(const std::string& name) { return loadCourse(std::string(TEST_MAPS) + "/" + name); }

Options quick(uint64_t seed = 1) {
    Options options;
    options.seconds = 0.5f;
    options.seed = seed;
    return options;
}

// What a fresh game makes of the commands.
struct Played {
    RunPhase phase;
    uint32_t stage;
    float fastestTurn = 0, hardestTurn = 0;  // degrees per second, and per second squared
    int forwardInAir = 0, forwardAndSide = 0;
    float steepestPitch = 0;
};
Played play(const Course& course, const std::vector<Command>& commands) {
    Run run(course.world(), course.config());
    Played r{};
    const float dt = course.config().tick;
    float yaw = course.world().data().spawns[0].yaw, rate = 0;
    for (const Command& c : commands) {
        const float newRate = (c.yaw - yaw) / dt;
        r.fastestTurn = std::max(r.fastestTurn, std::abs(newRate));
        r.hardestTurn = std::max(r.hardestTurn, std::abs(newRate - rate) / dt);
        yaw = c.yaw;
        rate = newRate;
        r.steepestPitch = std::max(r.steepestPitch, std::abs(c.pitch));
        r.forwardInAir += c.forward != 0 && !run.player().onGround();
        r.forwardAndSide += c.forward != 0 && c.side != 0;
        run.tick(c);
    }
    r.phase = run.phase();
    r.stage = run.stage();
    return r;
}

constexpr float kRounding = 1.01f;

}  // namespace

TEST(finishes_the_testroom) {
    const Course course = testCourse("testroom");
    const Solution s = solve(course, quick());
    CHECK(!s.obstacle);
    const Played p = play(course, s.commands);
    CHECK(p.phase == RunPhase::Finished);
    CHECK(p.stage == 1);
}

TEST(finishes_a_map_with_gaps_a_turn_and_a_surf_ramp) {
    const Course course = testCourse("mixed");
    const Solution s = solve(course, quick());
    CHECK(!s.obstacle);
    const Played p = play(course, s.commands);
    CHECK(p.phase == RunPhase::Finished);
    CHECK(p.stage == 1);

    const RunReport report = examineRun(course, s.commands);
    CHECK(report.finished);
    CHECK(report.stages.size() == 2);
    CHECK(report.points.size() + 1 >= course.route().points().size());  // may finish before the last one
    int landings = 0, ramps = 0;
    for (const Touch& t : report.touches) ++(t.ramp ? ramps : landings);
    CHECK(landings >= 3);
    CHECK(ramps >= 1);
}

TEST(touches_a_checkpoint_beside_the_straight_way) {
    const Course course = testCourse("detour");
    const Solution s = solve(course, quick());
    CHECK(!s.obstacle);
    const Played p = play(course, s.commands);
    CHECK(p.phase == RunPhase::Finished);
    CHECK(p.stage == 1);
}

TEST(input_stays_within_what_hands_can_do) {
    const Course course = testCourse("mixed");
    for (const Skill& skill : {cleanSkill(), casualSkill()}) {
        Options options = quick();
        options.skill = skill;
        Solution s = solve(course, options);
        setPitch(course, s.commands);
        const Played p = play(course, s.commands);
        CHECK(p.phase == RunPhase::Finished);
        CHECK(p.fastestTurn <= skill.yawRate * kRounding);
        CHECK(p.hardestTurn <= skill.yawAccel * kRounding);
        CHECK(p.fastestTurn > skill.slowestStrafe);  // it does strafe
        CHECK(p.forwardInAir == 0);
        CHECK(p.forwardAndSide == 0);
        CHECK(p.steepestPitch > 2 && p.steepestPitch < 45);
    }
}

TEST(a_casual_player_needs_longer) {
    const Course course = testCourse("mixed");
    Options casual = quick();
    casual.skill = casualSkill();
    const Solution slow = solve(course, casual), fast = solve(course, quick());
    CHECK(slow.commands.size() > fast.commands.size());
}

TEST(the_same_seed_gives_the_same_run_with_any_number_of_threads) {
    const Course course = testCourse("mixed");
    Options one = quick(), many = quick();
    one.threads = 1;
    many.threads = 5;
    const Solution a = solve(course, one), b = solve(course, many), other = solve(course, quick(2));
    CHECK(!a.commands.empty());
    CHECK(a.commands == b.commands);
    CHECK(a.commands != other.commands);
}

TEST(names_a_gap_that_is_too_wide) {
    // Blocks end at x = 740 and start again at x = 1440.
    const Course course = testCourse("wide_gap");
    const Solution s = solve(course, quick());
    CHECK(s.commands.empty());
    CHECK(s.obstacle.has_value());
    if (!s.obstacle) return;
    const Obstacle& o = *s.obstacle;
    CHECK_NEAR(course.route().points()[o.point].position.x, 1504, 1);
    CHECK_NEAR(course.route().points()[o.lastPoint].position.x, 676, 1);
    CHECK(o.crossed);
    CHECK(o.from.x > 612 - 16 && o.from.x < 740 + 16);
    // The box of the player reaches 16 units ahead of its feet.
    CHECK_NEAR(o.tooShort, 1440 - (o.nearest.x + 16), 6);
    // From 250 u/s in the start area to the best strafing on three hops. Nobody flies 700 in 0.75 s.
    CHECK(o.bestSpeed > 300 && o.bestSpeed < 600);
    CHECK(o.tooShort > 700 - 600 * 0.8f - 32);
    CHECK(o.tooLow > 0);
    CHECK(describe(o, course).find("units too short") != std::string::npos);
}

TEST(names_a_step_that_is_too_high) {
    const Course course = testCourse("high_step");
    const Solution s = solve(course, quick());
    CHECK(s.obstacle.has_value());
    if (!s.obstacle) return;
    CHECK_NEAR(course.route().points()[s.obstacle->point].position.z, 90, 0.1);
    CHECK_NEAR(s.obstacle->targetHeight, 90, 0.2);
    CHECK(!s.obstacle->crossed);
    // A jump rises 57, and ducking lifts the feet by up to 8.5 more.
    CHECK_NEAR(s.obstacle->tooLow, 90 - 57 - 4, 6);
}

TEST(names_a_checkpoint_that_cannot_be_touched) {
    const Course course = testCourse("high_checkpoint");
    const Solution s = solve(course, quick());
    CHECK(s.obstacle.has_value());
    if (!s.obstacle) return;
    CHECK(s.obstacle->missedStage == 1u);
    CHECK(describe(*s.obstacle, course).find("checkpoint of stage 1") != std::string::npos);
}

// A hall with a slow start, a portal into a second hall that turns the player around, a teleport from its end
// to the last one, and a pit under everything.
Course portalCourse() {
    MapData map;
    map.meta.stageCount = 2;
    map.meta.preset = uint32_t(PresetId::Bhop);
    const auto hall = [&](Vec3 at) { addBox(map, at + Vec3{-300, -200, -32}, at + Vec3{900, 200, 0}); };
    const auto volume = [&](bmap::VolumeKind kind, Vec3 low, Vec3 high, uint32_t stage = 0, Vec3 param = {}, uint32_t target = 0) {
        addBox(map, low, high);
        const bmap::Brush box = map.brushes.back();
        map.brushes.pop_back();
        map.volumes.push_back({box.firstPlane, box.planeCount, uint32_t(kind), stage, param, {target}});
    };
    using enum bmap::VolumeKind;
    const Vec3 second{0, 5000, 500}, third{0, 9000, 0};
    for (const Vec3 at : {Vec3{}, second + Vec3{-600, 0, 0}, third}) hall(at);
    volume(Start, {-100, -200, 0}, {100, 200, 100});
    volume(NoJump, {-100, -200, 0}, {100, 200, 100});
    volume(SpeedLimit, {-100, -200, 0}, {100, 200, 100}, 0, {120, 0, 0});
    volume(Warp, {600, -200, 0}, {700, 200, 200}, 0, {}, 1);
    volume(Reset, second + Vec3{-700, -200, 0}, second + Vec3{-600, 200, 200}, 0, {}, 2);
    volume(Checkpoint, third + Vec3{-100, -200, 0}, third + Vec3{100, 200, 200}, 1);
    volume(Finish, third + Vec3{700, -200, 0}, third + Vec3{800, 200, 200});
    volume(Reset, {-5000, -5000, -900}, {15000, 15000, -700});
    map.spawns = {{{0, 0, 1}, 0}, {third + Vec3{0, 0, 1}, 0}};
    map.teleports = {{second, 180, {600, 0, 0}, uint32_t(bmap::VelocityRule::Keep), 0, {}},
                     {third + Vec3{0, 0, 1}, 0, {}, uint32_t(bmap::VelocityRule::Redirect), bmap::kTeleportTurnsView, {}}};
    map.rules = bmap::Rules{300, {}};
    return Course(std::move(map), Route({{{0, 0, 0}, 100}, {{600, 0, 0}, 100}}));
}

TEST(follows_the_rules_of_the_game_through_portals_and_teleports) {
    const Course course = portalCourse();
    int finished = 0, failed = 0;
    for (uint32_t seed = 0; seed < 40; ++seed) {
        test::Random random(seed);
        Run run(course.world(), course.config());
        Attempt attempt = course.spawn();
        float ahead = 0;
        Command command;
        for (int i = 0; i < 3000 && !attempt.failed && attempt.phase != RunPhase::Finished; ++i) {
            if (i % 15 == 0) command = test::keys(1, random.whole(0, 3) == 0 ? random.whole(-1, 1) : 0, 0, uint8_t(random.whole(0, 3)));
            command.yaw = ahead + float(seed) * std::sin(float(i) * 0.02f);
            const RunEvents events = run.tick(command);
            course.tick(attempt, command);
            if (events.facing) ahead = *events.facing > 90 ? 180 : 0;
            CHECK(attempt.failed == (events.reset || (attempt.failed && run.phase() == RunPhase::Finished)));
            if (attempt.failed) break;
            CHECK(attempt.player.origin == run.player().origin && attempt.player.velocity == run.player().velocity);
            CHECK(attempt.stage == run.stage() && attempt.phase == run.phase());
        }
        finished += attempt.phase == RunPhase::Finished;
        failed += attempt.failed;
    }
    CHECK(finished > 5 && failed > 5);
}

TEST(rejects_damaged_routes) {
    const std::string path = std::string(TEST_MAPS) + "/damaged_route.txt";
    for (const char* text : {"", "0 0 0 96\n", "0 0 0 96\n1 2 3\n", "0 0 0 96\nfar away\n", "0 0 0 96\n9 9 9 -1\n",
                             "0 0 0 96\n9 9 9 96 7\n", "5 5 5 96\n5 5 5 96\n"}) {
        std::ofstream(path) << text;
        std::string error;
        CHECK(!loadRoute(path, error));
        CHECK(!error.empty());
    }
    std::ofstream(path) << "0 0 0 96\n\n100 0 0 64\n";
    std::string error;
    const std::optional<Route> route = loadRoute(path, error);
    CHECK(route.has_value());
    if (route) CHECK_NEAR(route->length(), 100, 0.01);
    std::filesystem::remove(path);
}
