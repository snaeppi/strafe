#pragma once
// The hands of the bot. Turns a short plan ("strafe at this pace towards the route") into one
// Command per tick, with a view that moves like a mouse moved by a person.
#include "course.h"
#include "random.h"

namespace bhop::bot {

// What the player's hands can do. Every value is a limit or a range that plans stay inside.
struct Skill {
    float yawRate;    // degrees per second, never exceeded
    float yawAccel;   // degrees per second squared, never exceeded
    float slowestStrafe, fastestStrafe;   // yaw rate of a strafe, degrees per second
    float narrowestStrafe, widestStrafe;  // degrees to each side of where the player wants to go
    // Mistakes, as standard deviations. A run by a skill with mistakes shows a typical outcome.
    float keyDelay = 0;   // seconds from the view turning back to the strafe key following
    float paceError = 0;  // share by which a strafe is faster or slower than planned
    float aimError = 0;   // degrees
    float jumpError = 0;  // seconds, for jumps from a run
    bool makesMistakes() const { return keyDelay > 0 || paceError > 0 || aimError > 0 || jumpError > 0; }
};
Skill cleanSkill();
Skill casualSkill();

// What to do until the next landing or decision.
struct Plan {
    float runTime = 0;       // seconds on the ground before jumping
    bool jump = true;        // false: keep running, also over an edge
    float lookahead = 0.6f;  // aims at the route this many seconds ahead
    float sideways = 0;      // aims this many units to the left of the route
    float upwards = 0;       // and on ramps this many above it
    bool weave = true;       // alternate strafes. Otherwise turn only as far as the aim needs.
    float strafeRate = 200;  // degrees per second
    float strafeReach = 20;  // degrees to each side of the aim
    float duckAfter = -1;    // seconds after leaving the ground, never if negative
    float rampTime = 0.4f;   // seconds on a ramp until the next decision
};

struct Slip {  // the mistakes made while following one plan
    float keyDelay = 0, pace = 1, aim = 0, jump = 0;
};
Slip drawSlip(const Skill& skill, Random& random);

// Smooth yaw. Follows wanted turn rates or angles within the limits of a skill.
struct View {
    float yaw = 0, rate = 0, accel = 0;

    void turnAt(float wantedRate, const Skill& skill, float dt);
    // `wantedRate` is how fast the wanted angle itself turns.
    void turnTo(float wantedYaw, float wantedRate, const Skill& skill, float dt);
};

// Follows an angle that jumps about its trend, without falling behind the trend.
struct SteadyAngle {
    float angle = 0, rate = 0;
    void follow(float seen, float dt);
};

class Driver {
public:
    Driver(const Skill& skill, float yaw) : skill_(&skill) { view_.yaw = yaw; }

    void begin(const Plan& plan, const Slip& slip);
    // The input for the next tick of the current plan.
    Command drive(const Course& course, const Attempt& attempt, float along);
    // Tells the driver what the tick did.
    void observe(const Course& course, const Attempt& attempt, const TickEvents& events);

    const View& view() const { return view_; }
    bool ducking() const { return holdingDuck_; }
    float lookingAside() const { return lookingAside_; }  // degrees between the view and the aim
    float sinceGround() const { return sinceGround_; }
    float sinceRamp() const { return sinceRamp_; }
    float timeOnRamp() const { return onRampFor_; }
    bool onRamp() const { return sinceRamp_ < kRampMemory; }
    Vec3 rampNormal() const { return rampNormal_; }

private:
    // Contact with a ramp may skip ticks. The player still counts as riding it for this long.
    static constexpr float kRampMemory = 0.07f;

    Vec3 aimPoint(const Course& course, const PlayerState& player, float along) const;
    void run(Command& cmd, float bearing, float dt);
    void strafe(Command& cmd, float heading, float speed, float bearing, float dt);
    void glide(Command& cmd, float heading, float speed, float bearing, float dt);
    void ride(Command& cmd, const Course& course, const PlayerState& player, Vec3 aim, float dt);
    int8_t pressAfterDelay(int8_t side, float dt);

    const Skill* skill_;
    Plan plan_;
    Slip slip_;
    View view_;
    SteadyAngle rideYaw_;
    bool riding_ = false;
    float lookingAside_ = 0;
    int turn_ = 1;       // direction of the current strafe, 1 = left
    int8_t key_ = 0;     // side key held now
    float keyWait_ = 0;  // seconds that a changed key has been wanted
    float planTime_ = 0;
    float sinceGround_ = 0, sinceRamp_ = 1e3f, onRampFor_ = 0;
    bool holdingJump_ = false, holdingDuck_ = false;
    Vec3 rampNormal_;
};

}  // namespace bhop::bot
