#include "game/session.h"

#include <cstdlib>

#include "game/camera.h"
#include "game/hints.h"
#include "game/replay_player.h"
#include "tests/check.h"

using namespace strafe;

namespace {

std::shared_ptr<const Course> testCourse() {
    std::string error;
    auto course = loadCourse(TEST_MAP, error);
    if (!course) printf("cannot load %s: %s\nrun: python3 maps/testroom/make.py\n", TEST_MAP, error.c_str()), exit(1);
    return course;
}

bhop::Command forward(float yaw = 0) {
    bhop::Command c;
    c.yaw = yaw;
    c.forward = 1;
    return c;
}

// Runs forward until `done` or the limit. Returns whether it was done.
template <class F>
bool runUntil(Session& s, bhop::Command cmd, F done, int limit = 3000) {
    for (int i = 0; i < limit; ++i)
        if (done(s.tick(cmd))) return true;
    return false;
}

}  // namespace

TEST(timer_starts_when_leaving_the_start_area) {
    Session s(testCourse(), bhop::PresetId::Bhop);
    s.tick({});
    CHECK(s.current().phase == bhop::RunPhase::Armed);
    CHECK(runUntil(s, forward(), [](const SessionEvents& e) { return e.started; }));
    CHECK(s.current().phase == bhop::RunPhase::Running);
}

TEST(loading_a_position_makes_the_run_practice) {
    Session s(testCourse(), bhop::PresetId::Bhop);
    CHECK(!s.loadPosition());
    for (int i = 0; i < 50; ++i) s.tick(forward(20));
    const Motion saved = s.current();
    s.savePosition();
    for (int i = 0; i < 100; ++i) s.tick(forward(-20));
    CHECK(s.loadPosition());
    CHECK(s.practice());
    CHECK(s.current().origin == saved.origin);
    CHECK(s.current().velocity == saved.velocity);
    CHECK_NEAR(s.facing(), 20, 1e-6);
    CHECK(s.loadPosition());  // as often as the player likes
    s.restart();
    CHECK(!s.practice());
}

TEST(replay_reproduces_the_session) {
    Session s(testCourse(), bhop::PresetId::Bhop);
    for (int i = 0; i < 700; ++i) {
        bhop::Command c = forward(float(i % 90) * 0.3f);
        c.buttons = i % 3 ? bhop::kJump : 0;
        s.tick(c);
    }
    const Track track = simulate(s.course().world, s.replay());
    CHECK(track.motions.size() == s.replay().commands.size() + 1);
    CHECK(track.motions.back().origin == s.current().origin);
    CHECK(track.motions.back().velocity == s.current().velocity);
}

TEST(standing_still_does_not_grow_the_recording) {
    Session s(testCourse(), bhop::PresetId::Bhop);
    for (int i = 0; i < 20000; ++i) s.tick({});
    CHECK(s.replay().commands.size() < 3000);
}

TEST(frames_interpolate_between_ticks_but_not_across_teleports) {
    Motion a, b;
    a.origin = {0, 0, 0}, a.eye = 64;
    b.origin = {10, 0, 0}, b.eye = 47;
    CHECK_NEAR(interpolateEye(a, b, 0.25f).x, 2.5, 1e-5);
    CHECK_NEAR(interpolateEye(a, b, 0.5f).z, 55.5, 1e-5);
    b.teleported = true;
    CHECK_NEAR(interpolateEye(a, b, 0.25f).x, 10, 1e-5);
}

TEST(stairs_lift_the_view_gradually) {
    StairSmoother stairs;
    Motion a, b;
    a.grounded = b.grounded = true;
    b.origin = {2.5f, 0, 18};
    stairs.tick(a, b, 0.01f);
    CHECK_NEAR(b.origin.z + stairs.offset(1), 1.5, 1e-3);  // 150 units per second
    for (int i = 0; i < 20; ++i) stairs.tick(b, b, 0.01f);
    CHECK_NEAR(stairs.offset(1), 0, 1e-6);

    Motion slope = a;
    slope.origin = {2.5f, 0, 2.4f};
    stairs.tick(a, slope, 0.01f);
    CHECK_NEAR(stairs.offset(1), 0, 1e-6);
}

TEST(replay_player_seeks_and_stops_at_the_end) {
    auto track = std::make_shared<Track>();
    track->tick = 0.01f;
    track->motions.resize(1001);
    track->start = 300;
    ReplayPlayer player(track);
    CHECK_NEAR(player.position(), 200, 1e-3);  // one second before the timer starts
    const auto range = player.advance(0.1);
    CHECK(range.end - range.begin == 10 || range.end - range.begin == 9);
    player.changeSpeed(1);
    const double before = player.position();
    player.advance(0.1);
    CHECK_NEAR(player.position() - before, 20, 1e-3);
    player.seek(100);
    CHECK(player.atEnd());
    CHECK(!player.playing());
    player.advance(1);
    CHECK_NEAR(player.position(), 1000, 1e-6);
    player.toggle();  // play again from the start
    CHECK(player.playing());
    player.seek(-100);
    CHECK_NEAR(player.position(), 200, 1e-3);
}

TEST(only_strafed_jumps_are_rated) {
    const bhop::MoveConfig config = bhop::preset(bhop::PresetId::Bhop);
    StrafeMeter meter;
    Motion air, ground, jump;
    air.velocity = ground.velocity = {250, 0, 0};
    air.forward = ground.forward = 1;
    ground.grounded = true;
    jump = air;
    jump.jumped = true;
    const auto fly = [&](float faster) {  // turning left with A held, the wish direction square to the way of travel
        Motion from = air, to = air;
        from.forward = to.forward = 0;
        from.side = to.side = -1;
        for (int i = 0; i < 70; ++i) {
            to.yaw = from.yaw + 0.01f;
            to.velocity.x = from.velocity.x + faster;
            meter.tick(from, to, config);
            from = to;
        }
    };

    meter.tick(air, ground, config);  // the drop at the spawn
    for (int i = 0; i < 40; ++i) meter.tick(ground, ground, config);
    meter.tick(ground, jump, config);
    CHECK_NEAR(meter.last().speed, 250, 1e-3);
    CHECK(!meter.last().rated);  // nothing was strafed before the first jump

    fly(1);
    meter.tick(air, ground, config);
    meter.tick(ground, jump, config);
    CHECK(meter.last().rated);
    CHECK(meter.last().gain > 0.9f);
    CHECK_NEAR(meter.last().sync, 1, 1e-6);

    fly(-1);
    for (int i = 0; i < 3; ++i) meter.tick(ground, ground, config);  // a jump timed three ticks late still counts
    meter.tick(ground, jump, config);
    CHECK(meter.last().rated);
    CHECK_NEAR(meter.last().sync, 0, 1e-6);

    fly(1);
    for (int i = 0; i < 40; ++i) meter.tick(ground, ground, config);  // walking on ends the chain
    meter.tick(ground, jump, config);
    CHECK(!meter.last().rated);
}

TEST(a_replay_shows_the_last_jump_at_any_position) {
    auto track = std::make_shared<Track>();
    track->tick = 0.01f;
    track->motions.resize(1001);
    for (const size_t i : {400, 600}) track->motions[i].jumped = true;
    track->motions[400].velocity = {280, 0, 0};
    track->motions[600].velocity = {330, 0, 0};
    track->motions[800].teleported = true;
    ReplayPlayer player(track);
    CHECK_NEAR(player.jump().speed, 0, 1e-6);
    player.seek(4.5);
    CHECK_NEAR(player.jump().speed, 280, 1e-3);
    player.seek(2);
    CHECK_NEAR(player.jump().speed, 330, 1e-3);
    player.seek(-2);
    CHECK_NEAR(player.jump().speed, 280, 1e-3);
    player.seek(4);  // past the reset
    CHECK_NEAR(player.jump().speed, 0, 1e-6);
}

TEST(cameras_stay_out_of_walls) {
    const auto course = testCourse();
    const ScenicCamera camera(course->world, nullptr);
    const bhop::Aabb point{{-1, -1, -1}, {1, 1, 1}};
    for (double t = 0; t < 2 * ScenicCamera::kShotSeconds; t += 0.25) {
        const auto frame = camera.at(t);
        CHECK(!course->world.sweep(point, frame.pose.eye, frame.pose.eye).startSolid);
        CHECK(frame.fade >= 0 && frame.fade <= 1);
    }
}

TEST(the_title_camera_looks_past_a_ceiling) {
    // A straight way along x with a low roof over the place of the first shot.
    bhop::MapData map;
    bhop::addBox(map, {-2000, -2000, -64}, {22000, 2000, 0});
    bhop::addBox(map, {0, -2000, 300}, {1200, 2000, 340});
    const bhop::World world(std::move(map));
    Track way;
    for (int i = 0; i <= 1000; ++i) {
        Motion m;
        m.origin = {i * 20.0f, 0, 0};
        m.velocity = {600, 0, 0};
        way.motions.push_back(m);
    }
    const ScenicCamera camera(world, &way);
    for (int shot = 0; shot < 5; ++shot) {
        const CameraPose pose = camera.at((shot + 0.1) * ScenicCamera::kShotSeconds).pose;
        CHECK(world.sweep({}, pose.eye, pose.eye + bhop::Vec3{700, 0, 140}).fraction == 1);  // near the upper edge of the picture
        CHECK_NEAR(pose.eye.x, 20000 * (0.04 + 0.18 * shot), shot == 0 ? 2000 : 400);  // the others stay where they were
    }
}

TEST(hints_follow_what_the_player_does) {
    HintGuide guide(true);
    Motion a, b;
    a.grounded = b.grounded = true;
    CHECK(std::string(guide.current()->title) == "Move");
    b.origin.x = 10;
    for (int i = 0; i < 31; ++i) guide.tick(a, b, 0.01f);
    CHECK(std::string(guide.current()->title) == "Hop");
    a = b;
    a.grounded = false;
    b.jumped = true;
    for (int i = 0; i < 3; ++i) guide.tick(a, b, 0.01f);
    CHECK(std::string(guide.current()->title) == "Strafe in the air");
    b.surfing = true;
    b.grounded = false;
    guide.tick(a, b, 0.01f);
    CHECK(std::string(guide.current()->title) == "Surf the ramp");
    guide.skip();
    CHECK(!guide.current());
}
