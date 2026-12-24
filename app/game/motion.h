#pragma once
// What the screen, the HUD and the sound need to know about one tick. Live play and replays both
// produce it, so everything after the simulation treats them alike.
#include <cstdint>
#include <memory>
#include <vector>

#include "bhop/run.h"

namespace strafe {

struct Motion {
    bhop::Vec3 origin, velocity;
    float eye = 64, height = 62;
    float yaw = 0, pitch = 0;
    float landSpeed = 0;
    float surfTilt = 0;  // -1..1, the side the surfed ramp is on as seen by the player, + = right
    uint32_t ticks = 0;  // run timer
    uint32_t stage = 0;
    bhop::bmap::SurfaceKind surface = bhop::bmap::SurfaceKind::Stone;
    bhop::RunPhase phase = bhop::RunPhase::Idle;
    int8_t forward = 0, side = 0;
    uint8_t buttons = 0;
    bool grounded = false;
    bool jumped = false;
    bool landed = false;
    bool surfing = false;
    bool teleported = false;  // do not interpolate from the previous tick

    float speed() const { return bhop::length2D(velocity); }
    bhop::Vec3 eyePosition() const { return {origin.x, origin.y, origin.z + eye}; }
};

Motion observe(const bhop::Run& run, const bhop::World& world, const bhop::Command& cmd,
               const bhop::RunEvents& events);

// Eye position of a frame that lies `alpha` of the way between two ticks.
bhop::Vec3 interpolateEye(const Motion& from, const Motion& to, float alpha);
bhop::Vec3 interpolateOrigin(const Motion& from, const Motion& to, float alpha);

// Source glides the view up stairs instead of snapping it.
class StairSmoother {
public:
    void tick(const Motion& from, const Motion& to, float dt);
    float offset(float alpha) const { return before_ + (after_ - before_) * alpha; }
    void reset() { before_ = after_ = 0; }

private:
    float before_ = 0, after_ = 0;
};

// A replay played through the simulation, one Motion per tick.
struct Track {
    bhop::PresetId preset = bhop::PresetId::Stock;
    float tick = 0.015f;
    std::vector<Motion> motions;
    uint32_t start = 0;                // index of the first tick of the timed run
    uint32_t finishTicks = 0;          // 0 if the run never finished
    std::vector<uint32_t> splits;      // timer at the checkpoint of each stage, 0 if not reached

    float seconds() const { return float(finishTicks) * tick; }
    const Motion& at(size_t index) const { return motions[std::min(index, motions.size() - 1)]; }
};
Track simulate(const bhop::World& world, const bhop::Replay& replay);
// The same, or null if the run does not end as it did when it was recorded. The map has changed then.
std::shared_ptr<const Track> retrace(const bhop::World& world, const bhop::Replay& replay);

}  // namespace strafe
