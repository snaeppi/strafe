#include "game/game.h"

#include <algorithm>
#include <cmath>

#include "game/format.h"
#include "game/units.h"

namespace strafe {
namespace {

constexpr float kStride = 82;              // units between footsteps
constexpr float kQuietSpeed = 135;         // slower steps make no sound, as in CS:S
constexpr float kFinishPause = 1.1f;       // seconds between the finish and the result screen
constexpr float kDifferenceSeconds = 3;
constexpr double kShortestAttempt = 1;     // seconds, less is a slip of the finger
constexpr double kMaxFrame = 0.25;         // a longer gap is a stall, not motion

template <class... F>
struct Match : F... {
    using F::operator()...;
};

const char* viewName(ReplayPlayer::View view) {
    switch (view) {
        case ReplayPlayer::View::FirstPerson: return "First person";
        case ReplayPlayer::View::Chase: return "Chase camera";
        case ReplayPlayer::View::Free: return "Free camera";
    }
    return "";
}

}  // namespace

Game::Game(audio::Mixer& mixer, std::function<void(GameEvent)> notify) : mixer_(mixer), notify_(std::move(notify)) {
    apply(Settings{});
}

void Game::apply(const Settings& settings) {
    settings_ = settings;
    input_.setBindings(settings.bindings);
    input_.setLook(settings[Setting::Sensitivity], settings.on(Setting::InvertPitch));
    mixer_.setVolumes({.master = settings[Setting::MasterVolume], .effects = settings[Setting::EffectsVolume],
                       .wind = settings[Setting::WindVolume], .music = settings[Setting::MusicVolume],
                       .menu = settings[Setting::MenuVolume]});
}

void Game::begin() {
    endAttempt();
    paused_ = false;
    last_ = -1;
    message_.reset();
    shownSpeed_ = speedAge_ = trend_ = trendFrom_ = stride_ = surfHold_ = 0;
    input_.releaseAll();
}

void Game::showTitle(std::shared_ptr<const Course> course, std::shared_ptr<const Track> route) {
    begin();
    Title& title = scene_.emplace<Title>();
    title.course = std::move(course);
    title.camera.emplace(title.course->world, route.get());
    title.time = ScenicCamera::kShotSeconds * 0.12;  // skip most of the first fade from black
}

void Game::play(std::shared_ptr<const Course> course, bhop::PresetId preset, BestRun best, bool hints) {
    begin();
    Session session(std::move(course), preset);
    session.setBest(std::move(best));
    const bhop::MoveConfig config = session.config();
    Play& play = scene_.emplace<Play>(Play{.session = std::move(session), .clock = TickClock(config.tick)});
    if (hints) play.hints.emplace(config.holdToHop);
    placeView(play.session);
}

void Game::playScript(std::shared_ptr<const Course> course, bhop::Replay script, BestRun best) {
    play(std::move(course), script.preset, std::move(best), false);
    Play& play = std::get<Play>(scene_);
    play.script = std::move(script.commands);
    play.scripted = true;
}

void Game::watch(std::shared_ptr<const Course> course, std::shared_ptr<const Track> track, std::string title) {
    begin();
    scene_.emplace<Watch>(Watch{.course = std::move(course), .player = ReplayPlayer(std::move(track)), .camera = {}, .title = std::move(title)});
}

void Game::setPaused(bool paused) {
    if (paused == paused_) return;
    paused_ = paused;
    last_ = -1;
    input_.releaseAll();
}

void Game::placeView(const Session& session) { input_.setAngles(session.facing(), session.facingPitch()); }

void Game::restart() {
    std::visit(Match{[](std::monostate) {}, [](Title&) {},
                     [&](Play& play) { act(play, Action::Restart); },
                     [](Watch& watch) { watch.player.restart(); }}, scene_);
}

void Game::setBest(BestRun best) {
    if (Play* play = std::get_if<Play>(&scene_)) play->session.setBest(std::move(best));
}

void Game::skipHints() {
    if (Play* play = std::get_if<Play>(&scene_); play && play->hints) play->hints->skip();
}

std::optional<bhop::Replay> Game::attempt() const {
    const Play* play = std::get_if<Play>(&scene_);
    if (!play || play->scripted) return std::nullopt;
    bhop::Replay replay = play->session.replay();
    const bool played = std::ranges::any_of(replay.commands, [](const bhop::Command& c) { return c.forward || c.side || c.buttons; });
    if (!played || double(replay.commands.size()) * play->session.config().tick < kShortestAttempt) return std::nullopt;
    return replay;
}

void Game::endAttempt() {
    if (std::optional<bhop::Replay> replay = attempt()) notify_(AttemptEnded{std::move(*replay)});
}

void Game::putBack() {
    mixer_.play(audio::Cue::Reset);
    notify_(PutBack{});
}

void Game::push(const InputEvent& event) {
    if (!paused_) input_.push(event);
}

void Game::releaseKeys() { input_.releaseAll(); }

void Game::act(Play& play, Action action) {
    const bool wasPractice = play.session.practice();
    switch (action) {
        case Action::Restart:
            endAttempt();
            play.session.restart();
            play.difference.reset();
            play.sinceFinish = -1;
            placeView(play.session);
            putBack();
            message_.reset();
            break;
        case Action::RestartStage:
            play.session.restartStage();
            play.sinceFinish = -1;
            placeView(play.session);
            putBack();
            break;
        case Action::SavePosition:
            play.session.savePosition();
            mixer_.play(audio::Cue::Save);
            say("Position saved");
            break;
        case Action::LoadPosition:
            if (play.session.hasSavedPosition()) endAttempt();
            if (!play.session.loadPosition()) {
                say("No saved position yet. Press " + (settings_.bindings.keys(Action::SavePosition).empty() ? "the save key" : keyName(settings_.bindings.keys(Action::SavePosition).front())) + " to save one.");
                break;
            }
            play.sinceFinish = -1;
            play.difference.reset();
            placeView(play.session);
            putBack();
            if (!wasPractice) say("Practice. The timer does not count until you restart.", 3);
            break;
        default: break;
    }
}

void Game::hear(const Motion& from, const Motion& to, float tick) {
    if (to.jumped) mixer_.play(audio::Cue::Jump);
    if (to.landed) mixer_.play(audio::Cue::Land, to.landSpeed, to.surface), stride_ = 0;
    if (to.grounded && !to.landed && !to.teleported && to.speed() > kQuietSpeed) {
        stride_ += bhop::length2D(to.origin - from.origin);
        if (stride_ > kStride) {
            stride_ = 0;
            mixer_.play(audio::Cue::Step, std::min(to.speed() / 250, 1.2f), to.surface);
        }
    }
    if (to.surfing) surfHold_ = 0.07f, surfTilt_ = to.surfTilt, surfSurface_ = to.surface;
    else surfHold_ = std::max(0.0f, surfHold_ - tick);
}

void Game::tickPlay(Play& play, double tickTime) {
    bhop::Command cmd;
    if (play.scripted) {
        if (play.scriptAt == play.script.size()) return;
        cmd = play.script[play.scriptAt++];
        if (play.scriptAt == play.script.size()) notify_(ScriptFinished{});
    } else {
        cmd = input_.command(tickTime);
        const std::vector<Action> presses = input_.takePresses();
        for (const Action action : presses) act(play, action);
        if (!presses.empty()) cmd.yaw = input_.tickYaw(), cmd.pitch = input_.tickPitch();
    }

    Session& s = play.session;
    const SessionEvents e = s.tick(cmd);
    const float tick = s.config().tick;
    hear(s.previous(), s.current(), tick);
    if (e.turned) placeView(s);
    if (e.reset) putBack();
    if (e.started) {
        mixer_.play(audio::Cue::Start);
        play.difference.reset();
        message_.reset();
    }
    if (e.difference) play.difference = {*e.difference, 0};
    if (e.checkpoint && s.current().phase == bhop::RunPhase::Running) {
        mixer_.play(!e.difference ? audio::Cue::Checkpoint : *e.difference <= 0 ? audio::Cue::CheckpointAhead : audio::Cue::CheckpointBehind);
        say(s.course().stages.reached(*e.checkpoint));
    }
    if (e.finished) {
        const bool best = !s.practice() && e.difference.value_or(-1) < 0;
        mixer_.play(best ? audio::Cue::PersonalBest : audio::Cue::Finish);
        if (s.practice()) say("Practice finish " + formatTime(s.seconds(), 3) + ". Restart for a run that counts.", 4);
        else play.sinceFinish = 0;
        notify_(RunFinished{s.replay(), s.seconds(), e.difference, s.practice()});
    }
    if (play.hints) {
        play.hints->tick(s.previous(), s.current(), tick);
        if (play.hints->finished()) {
            play.hints.reset();
            notify_(HintsFinished{});
        }
    }
}

void Game::showSpeed(const Motion& motion, float dt) {
    speedAge_ += dt;
    if (speedAge_ < 0.05f) return;  // digits that change faster than this cannot be read
    const float change = (motion.speed() - trendFrom_) / speedAge_;
    trend_ += (std::clamp(change, -2000.0f, 2000.0f) - trend_) * 0.35f;
    trendFrom_ = shownSpeed_ = motion.speed();
    speedAge_ = 0;
}

void Game::fillHud(HudModel& hud, const Course& course, const Motion& m) const {
    hud.visible = !paused_;
    hud.speed = shownSpeed_;
    hud.trend = trend_;
    hud.phase = m.phase;
    hud.stage = course.stages.progress(m.stage, course.stageCount());
    hud.forward = m.forward;
    hud.side = m.side;
    hud.buttons = m.buttons;
    hud.message = message_;
}

void Game::setSoundScene(const Motion* m) {
    audio::Scene scene;
    if (m && !paused_) {
        scene.speed = bhop::length(m->velocity);
        scene.surf = surfHold_ > 0 ? 1 : 0;
        scene.surfTilt = surfTilt_;
        scene.surface = surfSurface_;
        scene.audible = true;
    }
    mixer_.setScene(scene);
}

GamePicture Game::frame(double now) {
    const float dt = last_ < 0 ? 0 : float(std::clamp(now - last_, 0.0, kMaxFrame));
    const bool resumed = last_ < 0;
    last_ = now;
    if (message_ && !paused_ && (message_->age += dt) > message_->duration) message_.reset();

    return std::visit(
        Match{[&](std::monostate) {
                  setSoundScene(nullptr);
                  GamePicture p;
                  p.hud.fade = 1;
                  return p;
              },
              [&](Title& title) { return frameTitle(title, dt); },
              [&](Play& play) {
                  if (resumed) play.clock.resume(now);
                  return framePlay(play, now, dt);
              },
              [&](Watch& watch) { return frameWatch(watch, now, dt); }},
        scene_);
}

GamePicture Game::frameTitle(Title& title, float dt) {
    title.time += dt;
    const ScenicCamera::Frame f = title.camera->at(title.time);
    setSoundScene(nullptr);
    GamePicture p{.eye = f.pose.eye, .yaw = f.pose.yaw, .pitch = f.pose.pitch, .figure = {}, .hud = {}};
    p.hud.fade = f.fade;
    return p;
}

GamePicture Game::framePlay(Play& play, double now, float dt) {
    if (!paused_) {
        const int due = play.clock.advance(now);
        const double tick = play.clock.tick();
        for (int i = 0; i < due; ++i) tickPlay(play, play.clock.tickTime(0) + i * tick);
        if (play.difference && (play.difference->age += dt) > kDifferenceSeconds && play.sinceFinish < 0) play.difference.reset();
        if (play.sinceFinish >= 0 && (play.sinceFinish += dt) > kFinishPause) {
            play.sinceFinish = -1;
            notify_(FinishShown{});
        }
        showSpeed(play.session.current(), dt);
    }
    const Session& s = play.session;
    const Motion &from = s.previous(), &to = s.current();
    const float alpha = play.clock.alpha();
    setSoundScene(&to);

    GamePicture p;
    p.eye = interpolateEye(from, to, alpha);
    p.eye.z += s.stairOffset(alpha);
    if (play.scripted) {
        p.yaw = to.teleported ? to.yaw : from.yaw + wrapDegrees(to.yaw - from.yaw) * alpha;
        p.pitch = to.teleported ? to.pitch : from.pitch + (to.pitch - from.pitch) * alpha;
    } else {
        p.yaw = input_.yaw();
        p.pitch = input_.pitch();
    }
    if (settings_.on(Setting::Ghost))
        if (const auto ghost = s.ghost(alpha)) {
            // Fade out when it stands where the camera is, or it would fill the screen.
            const float distance = bhop::length(ghost->origin - interpolateOrigin(from, to, alpha));
            p.figure = {ghost->origin, ghost->yaw, ghost->height, 0.55f * std::clamp((distance - 40) / 120, 0.0f, 1.0f)};
        }

    HudModel& hud = p.hud;
    fillHud(hud, s.course(), to);
    hud.practice = s.practice();
    const float partial = to.phase == bhop::RunPhase::Running && to.ticks > 0 ? alpha - 1 : 0;
    hud.seconds = (float(to.ticks) + partial) * s.config().tick;
    hud.difference = play.difference;
    hud.jump = s.meter().last();
    if (play.hints) {
        hud.hint = play.hints->current();
        const char* title = hud.hint ? hud.hint->title : nullptr;
        play.hintAge = title == play.hintTitle ? play.hintAge + dt : 0;
        play.hintTitle = title;
        hud.hintAge = play.hintAge;
    }
    return p;
}

GamePicture Game::frameWatch(Watch& watch, double now, float dt) {
    ReplayPlayer& player = watch.player;
    if (!paused_) {
        input_.command(now);
        for (const InputEvent& e : input_.takeKeys()) {
            constexpr KeyCode kSpace = 0x31, kLeft = 0x7B, kRight = 0x7C, kDown = 0x7D, kUp = 0x7E, kC = 0x08, kR = 0x0F;
            switch (e.key) {
                case kSpace: player.toggle(); break;
                case kLeft: player.seek(-3); break;
                case kRight: player.seek(3); break;
                case kUp: player.changeSpeed(1); break;
                case kDown: player.changeSpeed(-1); break;
                case kR: player.restart(); break;
                case kC:
                    player.nextView();
                    if (player.view() == ReplayPlayer::View::Free) {
                        const Motion& m = player.to();
                        const CameraPose pose = chase(watch.course->world, m.origin, m.yaw, m.pitch);
                        watch.camera.place(pose);
                        input_.setAngles(pose.yaw, pose.pitch);
                    }
                    break;
                default: break;
            }
        }
        const auto passed = player.advance(dt);
        const Track& track = player.track();
        if (passed.end - passed.begin < 60)
            for (size_t i = passed.begin; i < passed.end; ++i) hear(track.at(i - 1), track.at(i), track.tick);
        showSpeed(player.from(), dt);
    }
    const Motion &from = player.from(), &to = player.to();
    const float alpha = player.alpha();
    const bool moving = player.playing() && !paused_;
    setSoundScene(moving ? &to : nullptr);

    GamePicture p;
    const bhop::Vec3 origin = interpolateOrigin(from, to, alpha);
    const float yaw = to.teleported ? to.yaw : from.yaw + wrapDegrees(to.yaw - from.yaw) * alpha;
    const float pitch = to.teleported ? to.pitch : from.pitch + (to.pitch - from.pitch) * alpha;
    switch (player.view()) {
        case ReplayPlayer::View::FirstPerson:
            p.eye = interpolateEye(from, to, alpha);
            p.yaw = yaw, p.pitch = pitch;
            break;
        case ReplayPlayer::View::Chase: {
            const CameraPose pose = chase(watch.course->world, origin, yaw, pitch);
            p.eye = pose.eye, p.yaw = pose.yaw, p.pitch = pose.pitch;
            break;
        }
        case ReplayPlayer::View::Free: {
            watch.camera.look(input_.yaw(), input_.pitch());
            const auto axis = [&](Action plus, Action minus) { return float(input_.held(plus)) - float(input_.held(minus)); };
            if (!paused_)
                watch.camera.move(axis(Action::Forward, Action::Back), axis(Action::Right, Action::Left),
                                  input_.held(Action::Duck), dt);
            p.eye = watch.camera.pose().eye, p.yaw = watch.camera.pose().yaw, p.pitch = watch.camera.pose().pitch;
            break;
        }
    }
    if (player.view() != ReplayPlayer::View::FirstPerson) p.figure = {origin, yaw, to.height, 0.95f};

    const Track& track = player.track();
    HudModel& hud = p.hud;
    fillHud(hud, *watch.course, from);
    hud.seconds = float(from.ticks) * track.tick;
    hud.firstPerson = player.view() == ReplayPlayer::View::FirstPerson;
    hud.jump = player.jump();
    HudModel::Playback& playback = hud.playback.emplace();
    playback = {.position = player.position(), .length = player.length(), .marks = {double(track.start)}, .speed = player.speed(),
                .playing = player.playing(), .view = viewName(player.view()), .title = watch.title.c_str()};
    for (const uint32_t split : track.splits)
        if (split) playback.marks.push_back(double(track.start) + split);
    return p;
}

}  // namespace strafe
