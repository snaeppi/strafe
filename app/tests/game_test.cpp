#include "game/game.h"

#include <algorithm>
#include <cstring>

#include "game/format.h"
#include "tests/check.h"

using namespace strafe;

namespace {

void addVolume(bhop::MapData& map, bhop::bmap::VolumeKind kind, bhop::Vec3 lo, bhop::Vec3 hi, uint32_t stage = 0) {
    const auto first = uint32_t(map.planes.size());
    for (const bhop::Plane& p : {bhop::Plane{{1, 0, 0}, hi.x}, {{-1, 0, 0}, -lo.x}, {{0, 1, 0}, hi.y}, {{0, -1, 0}, -lo.y}, {{0, 0, 1}, hi.z}, {{0, 0, -1}, -lo.z}})
        map.planes.push_back(p);
    map.volumes.push_back({.firstPlane = first, .planeCount = 6, .kind = uint32_t(kind), .stage = stage, .param = {}, .reserved = 0});
}

// A straight corridor: start, one checkpoint and the finish on flat ground.
std::shared_ptr<const Course> corridor(float finish = 1000) {
    bhop::MapData map;
    strcpy(map.meta.name, "corridor");
    map.meta.preset = uint32_t(bhop::PresetId::Bhop);
    map.meta.stageCount = 2;
    bhop::addBox(map, {-500, -500, -32}, {3000, 500, 0});
    using enum bhop::bmap::VolumeKind;
    addVolume(map, Start, {-100, -500, 0}, {100, 500, 200});
    addVolume(map, Checkpoint, {500, -500, 0}, {600, 500, 200}, 1);
    addVolume(map, Finish, {finish, -500, 0}, {finish + 200, 500, 200});
    map.spawns = {{{0, 0, 0.1f}, 0}, {{550, 0, 0.1f}, 0}};
    return std::make_shared<const Course>(Course{"corridor", "", "Corridor", bhop::PresetId::Bhop, bhop::World(std::move(map)), {}});
}

struct Fixture {
    audio::Mixer mixer;
    std::vector<GameEvent> events;
    Game game{mixer, [this](GameEvent e) { events.push_back(std::move(e)); }};
    double now = 50;
    GamePicture picture;

    void frames(int count) {
        for (int i = 0; i < count; ++i) picture = game.frame(now += 1 / 120.0);
    }
    void key(KeyCode k, bool down) {
        game.push({.time = now, .kind = down ? InputEvent::Kind::KeyDown : InputEvent::Kind::KeyUp, .key = k});
    }
    template <class T>
    const T* find() const {
        for (const GameEvent& e : events)
            if (const T* t = std::get_if<T>(&e)) return t;
        return nullptr;
    }
};
constexpr KeyCode kW = 0x0D, kR = 0x0F, kF = 0x03, kG = 0x05;

}  // namespace

TEST(a_run_from_start_to_result_screen) {
    Fixture f;
    f.game.play(corridor(), bhop::PresetId::Bhop, {}, false);
    f.frames(30);
    CHECK(f.picture.hud.phase == bhop::RunPhase::Armed);
    f.key(kW, true);
    f.frames(120 * 6);
    const RunFinished* run = f.find<RunFinished>();
    CHECK(run && !run->practice && run->replay.ticks > 0);
    CHECK(f.find<FinishShown>());
    if (!run) return;
    CHECK_NEAR(run->seconds, float(run->replay.ticks) * 0.01f, 1e-4);

    // Beating it: the same input again shows the difference at the checkpoint and the finish.
    const auto best = retrace(corridor()->world, run->replay);
    CHECK(best);
    bhop::Replay again = run->replay;
    Fixture g;
    g.game.playScript(corridor(), again, {run->replay.ticks, best});
    g.frames(120 * 6);
    const RunFinished* second = g.find<RunFinished>();
    CHECK(second && second->difference);
    if (second && second->difference) CHECK_NEAR(*second->difference, 0, 1e-6);
}

TEST(a_best_run_from_before_the_map_changed_keeps_only_its_time) {
    Fixture f;
    f.game.play(corridor(), bhop::PresetId::Bhop, {}, false);
    f.key(kW, true);
    f.frames(120 * 6);
    const RunFinished* old = f.find<RunFinished>();
    CHECK(old);
    if (!old) return;
    const uint32_t ticks = old->replay.ticks;
    const auto changed = corridor(1300);  // farther away
    CHECK(retrace(corridor()->world, old->replay));
    CHECK(!retrace(changed->world, old->replay));

    Fixture g;
    g.game.play(changed, bhop::PresetId::Bhop, {ticks, retrace(changed->world, old->replay)}, false);
    g.key(kW, true);
    for (int i = 0; i < 120 * 7 && !g.find<RunFinished>(); ++i) {
        g.frames(1);
        CHECK(g.picture.figure.opacity == 0);  // no ghost
        CHECK(g.find<RunFinished>() || !g.picture.hud.difference);
    }
    const RunFinished* run = g.find<RunFinished>();
    CHECK(run && run->difference);
    if (run && run->difference) CHECK_NEAR(*run->difference, (float(run->replay.ticks) - float(ticks)) * 0.01f, 1e-5);
}

TEST(practice_runs_are_marked) {
    Fixture f;
    f.game.play(corridor(), bhop::PresetId::Bhop, {}, false);
    f.key(kW, true);
    f.frames(120);
    f.key(kF, true), f.key(kF, false);
    f.frames(10);
    f.key(kG, true), f.key(kG, false);
    f.frames(120 * 6);
    const RunFinished* run = f.find<RunFinished>();
    CHECK(run && run->practice);
    CHECK(!f.find<FinishShown>());
}

TEST(every_attempt_is_handed_over_once) {
    Fixture f;
    const auto attempts = [&] {
        std::vector<bhop::Replay> found;
        for (const GameEvent& e : f.events)
            if (const auto* a = std::get_if<AttemptEnded>(&e)) found.push_back(a->replay);
        return found;
    };
    f.game.play(corridor(), bhop::PresetId::Bhop, {}, false);
    f.key(kW, true);
    f.frames(120 * 2);
    const float reached = f.picture.eye.x;
    f.key(kR, true), f.key(kR, false);
    f.frames(2);
    CHECK(attempts().size() == 1);
    if (attempts().empty()) return;
    const bhop::Replay first = attempts().front();
    CHECK(first.ticks == 0);  // it never got to the finish
    const Track track = simulate(corridor()->world, first);
    CHECK_NEAR(track.motions.back().origin.x, reached, 10);

    f.frames(120 * 6);  // still running forward, now to the finish
    CHECK(f.find<RunFinished>());
    CHECK(f.game.attempt() && f.game.attempt()->ticks > 0);  // what is saved when the app quits
    f.game.showTitle(corridor(), nullptr);
    CHECK(attempts().size() == 2 && attempts().back().ticks > 0);
    CHECK(!f.game.attempt());
}

TEST(standing_still_slips_and_scripts_are_no_attempts) {
    Fixture f;
    f.game.play(corridor(), bhop::PresetId::Bhop, {}, false);
    f.frames(120 * 3);
    f.key(kR, true), f.key(kR, false);
    f.frames(5);
    f.key(kW, true);
    f.frames(60);
    f.key(kR, true), f.key(kR, false);
    f.frames(5);
    bhop::Replay script{.map = "corridor", .preset = bhop::PresetId::Bhop, .ticks = 0, .commands = {}};
    script.commands.resize(300, {.yaw = 0, .pitch = 0, .forward = 1, .side = 0, .buttons = 0});
    f.game.playScript(corridor(), script, {});
    f.frames(120 * 4);
    f.game.showTitle(corridor(), nullptr);
    CHECK(!f.find<AttemptEnded>());
}

TEST(loading_a_position_keeps_what_came_before) {
    Fixture f;
    f.game.play(corridor(), bhop::PresetId::Bhop, {}, false);
    f.key(kW, true);
    f.frames(120);
    f.key(kG, true), f.key(kG, false);  // nothing saved yet, so nothing ends
    f.frames(5);
    CHECK(!f.find<AttemptEnded>());
    f.key(kF, true), f.key(kF, false);
    f.frames(60);
    f.key(kG, true), f.key(kG, false);
    f.frames(5);
    CHECK(f.find<AttemptEnded>());
}

TEST(pausing_stops_time) {
    Fixture f;
    f.game.play(corridor(), bhop::PresetId::Bhop, {}, false);
    f.key(kW, true);
    f.frames(140);
    const GamePicture before = f.picture;
    f.game.setPaused(true);
    f.frames(500);
    CHECK_NEAR(f.picture.eye.x, before.eye.x, 0.5);
    CHECK_NEAR(f.picture.hud.seconds, before.hud.seconds, 0.02);
    f.game.setPaused(false);
    f.frames(2);
    CHECK_NEAR(f.picture.eye.x, before.eye.x, 8);
}

TEST(restarting_looks_along_the_start) {
    Fixture f;
    f.game.play(corridor(), bhop::PresetId::Bhop, {}, false);
    f.game.push({.time = f.now, .kind = InputEvent::Kind::MouseMove, .dx = -2000, .dy = 300});
    f.frames(10);
    CHECK_NEAR(f.picture.yaw, 88, 0.01);
    f.key(kR, true);
    f.frames(4);
    CHECK_NEAR(f.picture.yaw, 0, 1e-4);
    CHECK_NEAR(f.picture.pitch, 0, 1e-4);
}

TEST(the_app_hears_whenever_the_player_is_put_back) {
    Fixture f;
    const auto count = [&] { return std::ranges::count_if(f.events, [](const GameEvent& e) { return std::holds_alternative<PutBack>(e); }); };
    f.game.play(corridor(), bhop::PresetId::Bhop, {}, false);
    f.key(kW, true);
    f.frames(60);
    CHECK(count() == 0);
    f.key(kF, true);
    f.frames(4);
    CHECK(count() == 0);  // saving a position is no way back
    f.key(kG, true);
    f.frames(4);
    CHECK(count() == 1);
    f.key(kR, true);
    f.frames(30);  // held, it still counts once
    CHECK(count() == 2);
}

TEST(times_are_cut_like_a_stopwatch) {
    CHECK(formatTime(0) == "0.00");
    CHECK(formatTime(59.999) == "59.99");
    CHECK(formatTime(1000 * 0.015f, 3) == "15.000");
    int wrong = 0;
    for (const int milliseconds : {10, 15})  // every finish time up to an hour
        for (int ticks = 1; ticks * milliseconds < 3600'000; ++ticks) {
            const int total = ticks * milliseconds;
            char exact[32];
            if (total < 60'000) snprintf(exact, sizeof exact, "%d.%03d", total / 1000, total % 1000);
            else snprintf(exact, sizeof exact, "%d:%02d.%03d", total / 60'000, total / 1000 % 60, total % 1000);
            wrong += formatTime(float(ticks) * (float(milliseconds) / 1000), 3) != exact;
        }
    CHECK(wrong == 0);
    CHECK(formatTime(61.5) == "1:01.50");
    CHECK(formatTime(3725.125, 3) == "1:02:05.125");
    CHECK(formatDifference(-1.5) == "\u22121.50");
    CHECK(formatDifference(0) == "\u00B10.00");
}

TEST(a_teleport_of_the_map_turns_the_view_at_once) {
    const auto walkInto = [](uint32_t flags, bool level) {
        bhop::MapData map = corridor()->world.data();
        addVolume(map, bhop::bmap::VolumeKind::Reset, {300, -500, 0}, {400, 500, 200});
        map.volumes.back().target = 1;
        map.teleports = {{.origin = {2000, 100, 0.1f}, .yaw = 90, .from = {}, .velocity = uint32_t(bhop::bmap::VelocityRule::Stop), .flags = flags, .reserved = {}}};
        Fixture f;
        f.game.play(std::make_shared<const Course>(Course{"corridor", "", "Corridor", bhop::PresetId::Bhop, bhop::World(std::move(map)), {}}),
                    bhop::PresetId::Bhop, {}, false);
        f.frames(30);
        f.game.push({.time = f.now, .kind = InputEvent::Kind::MouseMove, .dy = 200});  // look down
        f.frames(5);
        const float pitch = f.picture.pitch;
        CHECK(std::abs(pitch) > 1);
        f.key(kW, true);
        for (int i = 0; i < 600 && f.picture.eye.x < 1000; ++i) {
            f.frames(1);
            CHECK(f.picture.eye.x < 410 || f.picture.eye.x > 1900);  // never on the way between the two
        }
        CHECK(f.picture.eye.x > 1900);
        CHECK_NEAR(f.picture.yaw, flags ? 90 : 0, 0.01);
        CHECK_NEAR(f.picture.pitch, level ? 0 : pitch, 0.01);
        f.frames(60);
        CHECK_NEAR(f.picture.yaw, flags ? 90 : 0, 0.01);  // and the player goes on from there
        CHECK((flags ? f.picture.eye.y - 100 : f.picture.eye.x - 2000) > 50);
    };
    walkInto(bhop::bmap::kTeleportTurnsView, true);
    walkInto(0, false);
}

TEST(the_hud_says_where_on_the_map_the_player_is) {
    const StageNames plain, named{.names = {"Red", "", "Blue"}}, onePiece{.onePiece = true, .names = {}};
    CHECK(plain.progress(1, 9) == "Stage 2 of 9" && plain.reached(1) == "Stage 2" && plain.summary(9) == "9 stages");
    CHECK(plain.progress(0, 1).empty() && plain.summary(1) == "One stage");
    CHECK(named.progress(2, 3) == "Blue, stage 3 of 3" && named.reached(2) == "Blue" && named.reached(1) == "Stage 2");
    CHECK(onePiece.progress(0, 4).empty() && onePiece.progress(1, 4) == "Checkpoint 1 of 3" && onePiece.reached(1) == "Checkpoint 1");
    CHECK(onePiece.summary(4) == "In one piece, with 3 checkpoints" && onePiece.summary(2) == "In one piece, with one checkpoint");
}
