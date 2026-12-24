#pragma once
// A map with its route, and the rules of bhop::Run in a form that a search can copy cheaply.
#include "bhop/run.h"
#include "route.h"

namespace bhop::bot {

// Where one player stands in a run. Follows bhop::Run, with two differences: a run ends where Run
// would send the player back or stop the timer, and it has to touch every checkpoint. Run lets a player
// finish without them, but such a run has no split times to compare with.
struct Attempt {
    PlayerState player;
    RunPhase phase = RunPhase::Idle;
    uint32_t stage = 0;
    bool failed = false;
    uint32_t lingerTicks = 0;
};

class Course {
public:
    Course(MapData map, Route route);

    const World& world() const { return world_; }
    const Route& route() const { return route_; }
    const MoveConfig& config() const { return config_; }
    PresetId preset() const { return preset_; }
    const std::string& name() const { return name_; }

    Attempt spawn() const;
    TickEvents tick(Attempt& attempt, const Command& cmd) const;
    // The next checkpoint, if the route has left it behind at `along` and the player has not touched it.
    std::optional<uint32_t> missedStage(const Attempt& attempt, float along) const;

private:
    float endOf(const bmap::Volume& volume) const;
    void sendOn(Attempt& attempt, const bmap::Volume& volume, float yaw) const;

    std::string name_;
    PresetId preset_;
    MoveConfig config_;
    World world_;
    Route route_;
    std::vector<bmap::Volume> pushes_, triggers_, noJump_;
    std::vector<float> checkpointEnds_;  // by stage, where the route leaves its checkpoint
};

float headingOf(Vec3 velocity);        // degrees, like Command::yaw
float angleBetween(float from, float to);  // shortest turn in degrees, positive to the left

}  // namespace bhop::bot
