#pragma once
// Player movement. See docs/movement-spec.md for the behaviour this implements.
#include <cstdint>

#include "bhop/math.h"
#include "bhop/world.h"

namespace bhop {

enum class PresetId : uint32_t { Stock, Bhop, Surf };

struct MoveConfig {
    float tick = 0.015f;
    float gravity = 800;
    float accelerate = 5;
    float airAccelerate = 10;
    float airSpeedCap = 30;
    float friction = 4;
    float stopSpeed = 75;
    float runSpeed = 250;
    float maxVelocity = 3500;
    float jumpHeight = 57;
    float stepHeight = 18;
    bool holdToHop = false;
    bool limitHopSpeed = true;
    bool stamina = true;
};
MoveConfig preset(PresetId id);

enum Button : uint8_t {
    kJump = 1,
    kDuck = 2,
    kWalk = 4,
    kRespawn = 8,  // handled by Run: go to the current stage's spawn before this tick
};

// One tick of player input. Fully determines the tick together with the state.
struct Command {
    float yaw = 0;    // degrees, 0 looks along +x, positive turns left (towards +y)
    float pitch = 0;  // degrees, positive looks down
    int8_t forward = 0;  // -1, 0, 1
    int8_t side = 0;     // -1 left, 1 right
    uint8_t buttons = 0;
    bool operator==(const Command&) const = default;
};

// The hull is low in Ducked and GoingUp, and full height in the others.
enum class DuckPhase : uint8_t {
    Standing,
    GoingDown,
    Ducked,
    GoingUp,
    RisingBack,  // GoingDown was cancelled, the view is returning up
};

struct PlayerState {
    Vec3 origin;  // feet
    Vec3 velocity;
    Vec3 baseVelocity;
    uint32_t groundBrush = kNoBrush;  // kNoBrush while airborne
    float surfaceFriction = 1;
    float duckTimer = 0;  // seconds left in a transition
    float stamina = 0;    // seconds
    float fallSpeed = 0;  // downward speed at the start of the last airborne tick
    float eye = 64;       // above the origin, see eyeHeight()
    DuckPhase duck = DuckPhase::Standing;
    bool jumpHeld = false;
    bool duckHeld = false;
    bool onGround() const { return groundBrush != kNoBrush; }
    bool operator==(const PlayerState&) const = default;
};

Aabb playerHull(DuckPhase duck);
float eyeHeight(const PlayerState& state);

struct Contact {
    Vec3 normal;
    uint32_t brush;
};
// What happened during a tick, for sound, HUD and game rules.
struct TickEvents {
    bool jumped = false;
    bool landed = false;
    float landSpeed = 0;
    uint32_t contactCount = 0;
    Contact contacts[8];  // surfaces touched by the slide move
};

TickEvents step(PlayerState& state, const Command& cmd, const MoveConfig& config, const World& world);

}  // namespace bhop
