#include "game/session.h"

#include <filesystem>

#include "game/units.h"

namespace strafe {
namespace {

// Standing still in the start area must not make the recording grow without limit.
constexpr size_t kIdleCommands = 2000;
constexpr int kSettleTicks = 50;  // more than enough to drop from the spawn point to the floor

}  // namespace

std::shared_ptr<const Course> loadCourse(const std::string& path, std::string& error, StageNames stages) {
    std::optional<bhop::MapData> data = bhop::loadMap(path, error);
    if (!data) return nullptr;
    if (data->spawns.empty()) {
        error = path + " has no spawn point";
        return nullptr;
    }
    const auto text = [](const char (&s)[64]) { return std::string(s, strnlen(s, sizeof s)); };
    const bhop::bmap::Meta meta = data->meta;
    const auto preset = meta.preset <= uint32_t(bhop::PresetId::Surf) ? bhop::PresetId(meta.preset) : bhop::PresetId::Stock;
    return std::make_shared<const Course>(
        Course{text(meta.name), path, text(meta.title), preset, bhop::World(std::move(*data)), std::move(stages)});
}

Session::Session(std::shared_ptr<const Course> course, bhop::PresetId preset)
    : course_(std::move(course)), preset_(preset) {
    run_.emplace(course_->world, bhop::preset(preset));
    bhop::Run idle = *run_;
    for (int i = 0; i < kSettleTicks; ++i) idle.tick({});
    atRest_ = idle.player();
    placed();
}

void Session::placed() {
    const auto& spawns = course_->world.data().spawns;
    facing_ = spawns[std::min<size_t>(run_->stage(), spawns.size() - 1)].yaw;
    facingPitch_ = 0;
    bhop::Command cmd;
    cmd.yaw = facing_;
    current_ = observe(*run_, course_->world, cmd, {});
    current_.teleported = true;
    previous_ = current_;
    meter_.reset();
    stairs_.reset();
}

SessionEvents Session::tick(const bhop::Command& cmd) {
    if (run_->commands().size() > kIdleCommands && run_->phase() != bhop::RunPhase::Running && !practice_ &&
        run_->player() == atRest_) {
        run_->restart();
        for (int i = 0; i < kSettleTicks; ++i) run_->tick({});
    }

    const bhop::RunEvents events = run_->tick(cmd);
    previous_ = current_;
    current_ = observe(*run_, course_->world, cmd, events);
    meter_.tick(previous_, current_, run_->config());
    stairs_.tick(previous_, current_, run_->config().tick);
    if (events.started) practice_ = false;

    const bool toSpawn = events.reset && !events.moved;
    SessionEvents out{.started = events.started, .finished = events.finished, .reset = events.reset,
                      .turned = toSpawn || events.facing, .checkpoint = events.checkpoint, .difference = std::nullopt};
    if (toSpawn) placed();
    else if (events.facing) facing_ = current_.yaw, facingPitch_ = current_.pitch;
    if (practice_) return out;
    const auto compare = [&](uint32_t ticks) {
        if (ticks) out.difference = (float(run_->ticks()) - float(ticks)) * run_->config().tick;
    };
    if (events.finished) compare(best_.ticks);
    else if (events.checkpoint && run_->phase() == bhop::RunPhase::Running && best_.track && *events.checkpoint < best_.track->splits.size())
        compare(best_.track->splits[*events.checkpoint]);
    return out;
}

void Session::restart() {
    run_->restart();
    practice_ = false;
    placed();
}

void Session::restartStage() {
    run_->restartStage();
    placed();
}

void Session::savePosition() { saved_.emplace(SavedPosition{*run_, current_}); }

bool Session::loadPosition() {
    if (!saved_) return false;
    run_.emplace(saved_->run);
    practice_ = true;
    placed();
    current_ = saved_->motion;
    current_.teleported = true;
    previous_ = current_;
    facing_ = current_.yaw;
    facingPitch_ = current_.pitch;
    return true;
}

std::optional<Session::GhostPose> Session::ghost(float alpha) const {
    if (!best_.track || practice_ || current_.phase != bhop::RunPhase::Running) return std::nullopt;
    const Track& best = *best_.track;
    const size_t index = best.start + current_.ticks - std::min(current_.ticks, best.at(best.start).ticks);
    if (index >= best.motions.size()) return std::nullopt;
    const Motion& to = best.at(index);
    const Motion& from = best.at(index ? index - 1 : 0);
    return GhostPose{interpolateOrigin(from, to, alpha),
                     to.teleported ? to.yaw : from.yaw + wrapDegrees(to.yaw - from.yaw) * alpha, to.height};
}

bhop::Replay Session::replay() const {
    const bool finished = run_->phase() == bhop::RunPhase::Finished;
    return {.map = course_->name, .preset = preset_, .ticks = finished ? run_->ticks() : 0, .commands = run_->commands()};
}

}  // namespace strafe
