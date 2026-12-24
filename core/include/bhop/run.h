#pragma once
// Game rules on top of movement: timer, stages, resets, and replays.
#include <cstdint>
#include <optional>
#include <string>
#include <vector>

#include "bhop/movement.h"

namespace bhop {

enum class RunPhase : uint8_t { Idle, Armed, Running, Finished };  // Armed = inside Start

struct RunEvents {
    TickEvents move;
    bool started = false;
    bool finished = false;
    bool reset = false;                  // sent back this tick, to a spawn or another place
    bool moved = false;                  // taken somewhere else by a teleport of the map
    std::optional<float> facing;         // where a teleport makes the player look
    bool level = false;                  // with `facing`: the pitch goes to 0 too. A portal keeps it
    std::optional<uint32_t> checkpoint;  // newly reached stage
};

// One player on one map. Deterministic: the same commands give the same run.
class Run {
public:
    Run(const World& world, const MoveConfig& config);

    RunEvents tick(const Command& cmd);
    void restart();       // back to stage 0
    void restartStage();  // back to the current stage, recorded as kRespawn in the next command

    const PlayerState& player() const { return player_; }
    RunPhase phase() const { return phase_; }
    uint32_t stage() const { return stage_; }
    uint32_t ticks() const { return ticks_; }  // since the timer started
    float seconds() const { return float(ticks_) * config_.tick; }
    const MoveConfig& config() const { return config_; }
    // Commands since the last restart(). Replaying them on a fresh Run reproduces this one.
    const std::vector<Command>& commands() const { return commands_; }

private:
    void spawn(uint32_t stage);
    void applyPush();
    // The rules of volumes that change how the player moves, before the step.
    Command limited(Command cmd) const;
    void applyVolumes(const Command& cmd, RunEvents& events);

    const World& world_;
    MoveConfig config_;
    PlayerState player_;
    RunPhase phase_ = RunPhase::Idle;
    uint32_t stage_ = 0;
    uint32_t ticks_ = 0;
    uint32_t lingerTicks_ = 0;  // consecutive ticks spent standing in Linger volumes
    bool respawnPending_ = false;
    std::vector<Command> commands_;
};

// Puts a player where a teleport of the map leads. Returns where it makes the player look, if it does.
std::optional<float> teleport(PlayerState& player, const bmap::Teleport& t, bool warp, float yaw);
// Whether a player stands in the zone of a later stage. A teleport there is a way on, not the price of a mistake.
bool inLaterStage(const World& world, const PlayerState& player, uint32_t stage);

struct Replay {
    std::string map;
    PresetId preset = PresetId::Stock;
    uint32_t ticks = 0;  // finish time, 0 if unfinished
    std::vector<Command> commands;
};
// Loading rejects damaged files and input that no player could have given.
bool saveReplay(const Replay& replay, const std::string& path);
std::optional<Replay> loadReplay(const std::string& path);

}  // namespace bhop
