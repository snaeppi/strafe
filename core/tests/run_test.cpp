#include <cstring>

#include "bhop/run.h"
#include "check.h"
#include "scene.h"
#include "scratch_file.h"

using namespace test;
using bhop::bmap::VolumeKind;

namespace {

void addVolume(MapData& map, VolumeKind kind, Vec3 lo, Vec3 hi, uint32_t stage = 0, Vec3 param = {}) {
    addBox(map, lo, hi);
    const bmap::Brush box = map.brushes.back();
    map.brushes.pop_back();
    map.volumes.push_back({box.firstPlane, box.planeCount, uint32_t(kind), stage, param, {0}});
}

// A straight track along +x: start, checkpoint at 400, finish at 800, and a pit after 1000.
void addTrack(MapData& map) {
    addBox(map, {-500, -200, -32}, {1000, 200, 0});
    addVolume(map, VolumeKind::Start, {-100, -200, 0}, {100, 200, 100});
    addVolume(map, VolumeKind::Checkpoint, {400, -200, 0}, {420, 200, 100}, 1);
    addVolume(map, VolumeKind::Finish, {800, -200, 0}, {900, 200, 100});
    addVolume(map, VolumeKind::Reset, {-2000, -2000, -900}, {4000, 2000, -500});
    map.spawns = {{{0, 0, 1}, 0}, {{410, 0, 1}, 0}};
}

}  // namespace

TEST(timer_runs_from_leaving_start_to_touching_finish) {
    const World world = makeWorld(addTrack);
    Run run(world, preset(PresetId::Bhop));
    CHECK(run.phase() == RunPhase::Idle);
    run.tick({});
    CHECK(run.phase() == RunPhase::Armed);

    float startX = 0, finishX = 0;
    int sinceStart = -1;
    std::optional<uint32_t> checkpoint;
    for (int i = 0; i < 1000 && run.phase() != RunPhase::Finished; ++i) {
        const RunEvents e = run.tick(keys(1, 0));
        if (e.started) startX = run.player().origin.x, sinceStart = 0;
        else if (sinceStart >= 0) ++sinceStart;
        if (e.checkpoint) {
            CHECK(!checkpoint);
            checkpoint = e.checkpoint;
            CHECK_NEAR(run.player().origin.x, 400 - 16, 2.5);
        }
        if (e.finished) finishX = run.player().origin.x;
        CHECK(run.ticks() == uint32_t(std::max(sinceStart, 0)));
    }
    // The box is 16 units wide each way and moves 2.5 units a tick.
    CHECK(startX >= 116 && startX < 118.5f);
    CHECK(finishX > 784 && finishX <= 786.5f);
    CHECK(checkpoint == 1u);
    CHECK(run.stage() == 1);
    CHECK_NEAR(run.ticks(), (finishX - startX) / 2.5, 0.01);
    CHECK_NEAR(run.seconds(), double(run.ticks()) * 0.01, 1e-5);
    const uint32_t finalTicks = run.ticks();
    for (int i = 0; i < 20; ++i) CHECK(!run.tick(keys(1, 0)).finished);
    CHECK(run.ticks() == finalTicks);
}

TEST(going_back_into_start_rearms_the_timer) {
    const World world = makeWorld(addTrack);
    Run run(world, preset(PresetId::Bhop));
    for (int i = 0; i < 250; ++i) run.tick(keys(1, 0));
    CHECK(run.phase() == RunPhase::Running && run.stage() == 1);
    for (int i = 0; i < 250; ++i) run.tick(keys(-1, 0));
    CHECK(run.phase() == RunPhase::Armed && run.stage() == 0 && run.ticks() == 0);
}

TEST(falling_sends_the_player_to_the_current_stage) {
    const World world = makeWorld(addTrack);
    Run run(world, preset(PresetId::Bhop));
    bool finished = false, reset = false;
    uint32_t ticksAtReset = 0;
    for (int i = 0; i < 3000 && !reset; ++i) {
        const RunEvents e = run.tick(keys(1, 0));
        finished |= e.finished;
        reset = e.reset;
        ticksAtReset = run.ticks();
    }
    CHECK(finished && reset && ticksAtReset > 0);
    CHECK(run.player().origin == (Vec3{410, 0, 1}));
    CHECK(run.player().velocity == Vec3{});
}

TEST(lingering_on_a_block_resets_and_hopping_over_it_does_not) {
    for (const PresetId id : {PresetId::Bhop, PresetId::Surf}) {
        const MoveConfig config = preset(id);
        const World world = makeWorld([](MapData& map) {
            addBox(map, {-500, -500, -32}, {500, 500, 0});
            addVolume(map, VolumeKind::Linger, {-500, -500, 0}, {500, 500, 20}, 0, {0.15f, 0, 0});
            map.spawns = {{{0, 0, 1}, 0}};
        });
        Run run(world, config);
        int ticks = 0;
        while (!run.tick(keys(1, 0)).reset && ticks < 1000) ++ticks;
        CHECK(ticks + 1 == int(std::lround(0.15 / double(config.tick))));
        CHECK(run.player().origin == (Vec3{0, 0, 1}));
        for (int i = 0; i < 1000; ++i) CHECK(!run.tick(keys(0, 0, 0, kJump)).reset);
    }
}

TEST(push_volumes_carry_the_player) {
    const MoveConfig config = preset(PresetId::Bhop);
    const World sideways = makeWorld([](MapData& map) {
        addBox(map, {-3000, -500, -32}, {3000, 500, 0});
        addVolume(map, VolumeKind::Push, {-50, -500, 0}, {200, 500, 100}, 0, {300, 0, 0});
        map.spawns = {{{0, 0, 1}, 0}};
    });
    Run run(sideways, config);
    run.tick({});
    const float x = run.player().origin.x;
    run.tick({});
    CHECK_NEAR(run.player().origin.x - x, 3, 0.001);  // 300 u/s for 0.01 s
    CHECK_NEAR(length2D(run.player().velocity), 0, 0.001);  // it is not the player's own speed
    while (run.player().origin.x < 216) run.tick({});
    run.tick({});
    CHECK_NEAR(run.player().velocity.x, 300 * (1 - 4 * 0.01), 0.01);  // kept on leaving, less a tick of friction
    for (int i = 0; i < 300; ++i) run.tick({});
    CHECK(run.player().velocity == Vec3{});

    const World upwards = makeWorld([](MapData& map) {
        addBox(map, {-500, -500, -32}, {500, 500, 0});
        addVolume(map, VolumeKind::Push, {-500, -500, 0}, {500, 500, 100}, 0, {0, 0, 30000});
        map.spawns = {{{0, 0, 1}, 0}};
    });
    Run lifted(upwards, config);
    lifted.tick({});
    CHECK_NEAR(lifted.player().velocity.z, 30000 * 0.01 - 8, 0.01);
}

TEST(teleports_lead_to_their_own_place) {
    const MoveConfig config = preset(PresetId::Surf);
    const Vec3 arriving{300, 400, -600};
    const auto sentBy = [&](bmap::VelocityRule rule, uint32_t flags, bool ahead) {
        const World world = makeWorld([&](MapData& map) {
            addBox(map, {-9000, -9000, -9000}, {-8000, -8000, -8000});
            addVolume(map, VolumeKind::Reset, {-500, -500, -500}, {500, 500, 500});
            map.volumes.back().target = 1;
            if (ahead) addVolume(map, VolumeKind::Checkpoint, {900, 1900, 2900}, {1100, 2100, 3100}, 1);
            map.spawns = {{{0, 0, 0}, 0}, {{1000, 2000, 3000}, 0}};
            map.teleports = {{{1000, 2000, 3000}, 90, {0, 0, 0}, uint32_t(rule), flags, {}}};
        });
        Run run(world, config);
        PlayerState player = run.player();
        player.velocity = arriving;
        const RunEvents events = run.tick(keys(0, 0, 30));
        CHECK(events.moved);
        CHECK(events.reset == !ahead);
        CHECK(events.facing.has_value() == ((flags & bmap::kTeleportTurnsView) != 0));
        CHECK(events.level == events.facing.has_value());
        const std::optional<float> facing = teleport(player, world.data().teleports[0], false, 30);
        CHECK(facing == events.facing);
        CHECK(player.origin == (Vec3{1000, 2000, 3000}) && !player.onGround());
        return player.velocity;
    };
    using enum bmap::VelocityRule;
    CHECK(sentBy(Keep, 0, false) == arriving);
    CHECK(sentBy(Stop, 0, true) == Vec3{});
    CHECK(sentBy(KeepFall, bmap::kTeleportTurnsView, false) == (Vec3{0, 0, -600}));
    const Vec3 redirected = sentBy(Redirect, bmap::kTeleportTurnsView, true);
    CHECK_NEAR(redirected.x, 0, 1e-3);
    CHECK_NEAR(redirected.y, 500, 1e-3);
    CHECK_NEAR(redirected.z, -600, 1e-3);
}

TEST(warps_keep_the_way_the_player_moves) {
    for (const float turn : {0.0f, 180.0f, 90.0f}) {
        const World world = makeWorld([&](MapData& map) {
            addBox(map, {-500, -500, -32}, {500, 500, 0});
            addBox(map, {4500, -500, 968}, {5500, 500, 1000});
            addVolume(map, VolumeKind::Warp, {200, -500, 0}, {300, 500, 200});
            map.volumes.back().target = 1;
            map.spawns = {{{0, 10, 1}, 0}};
            map.teleports = {{{5000, 0, 1000}, turn, {200, 0, 0}, 0, 0, {}}};
        });
        Run run(world, preset(PresetId::Bhop));
        RunEvents events;
        Vec3 before;
        for (int i = 0; i < 500 && !events.moved; ++i) {
            before = run.player().origin;
            events = run.tick(keys(1, 0));
        }
        CHECK(events.moved && !events.reset);
        const Vec3 moved = run.player().origin - Vec3{5000, 0, 1000};
        const Vec3 expected = rotateZ(Vec3{before.x + 2.5f - 200, 10, 0.03125f}, double(turn));
        CHECK_NEAR(moved.x, expected.x, 0.01);
        CHECK_NEAR(moved.y, expected.y, 0.01);
        CHECK_NEAR(moved.z, 0, 0.1);
        const Vec3 speed = rotateZ({250, 0, 0}, double(turn));
        CHECK_NEAR(run.player().velocity.x, speed.x, 0.01);
        CHECK_NEAR(run.player().velocity.y, speed.y, 0.01);
        CHECK(events.facing == (turn == 0 ? std::nullopt : std::optional(turn)));
        CHECK(!events.level);
    }
}

TEST(a_block_with_its_own_teleport_sends_the_player_there) {
    const World world = makeWorld([](MapData& map) {
        addBox(map, {-500, -500, -32}, {500, 500, 0});
        addVolume(map, VolumeKind::Linger, {-500, -500, 0}, {500, 500, 20}, 0, {0.15f, 0, 0});
        map.volumes.back().target = 2;
        map.spawns = {{{0, 0, 1}, 0}};
        map.teleports = {{}, {{300, 0, 400}, 45, {}, uint32_t(bmap::VelocityRule::Stop), 0, {}}};
    });
    Run run(world, preset(PresetId::Bhop));
    RunEvents events;
    int ticks = 0;
    while (!events.moved && ticks < 100) events = run.tick({}), ++ticks;
    CHECK(ticks == 15 && events.reset);
    CHECK(run.player().origin == (Vec3{300, 0, 400}));
    // In the air it takes no time to linger.
    for (int i = 0; i < 50; ++i) CHECK(!run.tick({}).moved);
}

TEST(volumes_can_stop_the_timer_and_limit_the_player) {
    const World world = makeWorld([](MapData& map) {
        addBox(map, {-500, -200, -32}, {5000, 200, 0});
        addVolume(map, VolumeKind::Start, {-100, -200, 0}, {100, 200, 100});
        addVolume(map, VolumeKind::NoJump, {-100, -200, 0}, {100, 200, 100});
        addVolume(map, VolumeKind::SpeedLimit, {-100, -200, 0}, {100, 200, 100}, 0, {120, 0, 0});
        addVolume(map, VolumeKind::Cancel, {400, -200, 0}, {500, 200, 100});
        map.spawns = {{{0, 0, 1}, 0}};
        map.rules = bmap::Rules{200, {}};
    });
    Run run(world, preset(PresetId::Bhop));
    CHECK(run.config().maxVelocity == 200);
    bool running = false, jumped = false;
    for (int i = 0; i < 400 && run.player().origin.x < 300; ++i) {
        const bool inside = run.player().origin.x < 116;
        const RunEvents events = run.tick(keys(1, 0, 0, i % 2 ? kJump : 0));
        if (inside) CHECK(!events.move.jumped);
        jumped |= events.move.jumped;
        if (run.player().origin.x < 116) CHECK(length2D(run.player().velocity) <= 120.01f);
        CHECK(length2D(run.player().velocity) <= 200.01f);
        running |= run.phase() == RunPhase::Running;
    }
    CHECK(running && jumped);
    for (int i = 0; i < 200; ++i) run.tick(keys(1, 0));
    CHECK(run.phase() == RunPhase::Idle && run.ticks() == 0);
}

TEST(commands_reproduce_the_run) {
    const World world = makeWorld(addTrack);
    const MoveConfig config = preset(PresetId::Bhop);
    Random random(51);
    Run run(world, config);
    for (int i = 0; i < 30; ++i) run.tick(keys(1, 1));
    run.restart();
    CHECK(run.commands().empty());
    CHECK(run.phase() == RunPhase::Idle);
    std::vector<PlayerState> states;
    for (int i = 0; i < 1500; ++i) {
        if (i % 400 == 399) run.restartStage();
        run.tick(keys(1, random.whole(-1, 1), random.in(-30, 30), uint8_t(random.whole(0, 7))));
        states.push_back(run.player());
    }
    CHECK(run.commands().size() == 1500);

    const ScratchFile file("run.replay");
    CHECK(saveReplay({"track", PresetId::Bhop, run.ticks(), run.commands()}, file.path()));
    const auto replay = loadReplay(file.path());
    CHECK(replay.has_value());
    if (!replay) return;
    CHECK(replay->map == "track" && replay->preset == PresetId::Bhop && replay->ticks == run.ticks());
    CHECK(replay->commands == run.commands());
    Run again(world, config);
    for (size_t i = 0; i < replay->commands.size(); ++i) {
        again.tick(replay->commands[i]);
        CHECK(again.player() == states[i]);
    }
    CHECK(again.ticks() == run.ticks() && again.stage() == run.stage() && again.phase() == run.phase());
}

TEST(damaged_replays_are_rejected) {
    const ScratchFile file("damaged.replay");
    const Replay replay{"track", PresetId::Surf, 2, {keys(1, 0, 10), keys(0, -1, 20, kJump), keys(-1, 1, 30, kDuck)}};
    CHECK(saveReplay(replay, file.path()));
    const std::vector<char> good = readBytes(file.path());
    CHECK(loadReplay(file.path()).has_value());

    const auto loadsWith = [&](size_t offset, auto value) {
        std::vector<char> bytes = good;
        std::memcpy(bytes.data() + offset, &value, sizeof value);
        file.write(bytes);
        return loadReplay(file.path()).has_value();
    };
    constexpr size_t kCommands = 24 + 5;
    CHECK(!loadsWith(0, uint32_t(0)));                // magic
    CHECK(!loadsWith(4, uint32_t(1)));                // version
    CHECK(!loadsWith(8, uint32_t(3)));                // preset
    CHECK(!loadsWith(12, uint32_t(4)));               // finished after the last command
    CHECK(!loadsWith(16, uint32_t(0xFFFFFFFF)));      // name length
    CHECK(!loadsWith(20, uint32_t(0xFFFFFFFF)));      // command count
    CHECK(!loadsWith(kCommands, std::nanf("")));      // yaw
    CHECK(!loadsWith(kCommands + 8, int8_t(2)));      // forward
    CHECK(!loadsWith(kCommands + 9, int8_t(-128)));   // side
    CHECK(!loadsWith(kCommands + 10, uint8_t(0x80))); // buttons
    for (size_t length = 0; length < good.size(); ++length) {
        file.write(std::span(good).first(length));
        CHECK(!loadReplay(file.path()));
    }
    CHECK(!loadReplay("/nonexistent/replay"));
    CHECK(!loadReplay("/tmp"));
    CHECK(!saveReplay(replay, "/nonexistent/replay"));
}
