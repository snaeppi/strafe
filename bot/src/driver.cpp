#include "driver.h"

#include <numbers>

namespace bhop::bot {
namespace {

constexpr float kDegrees = 180 / std::numbers::pi_v<float>;
constexpr float kStandableNormalZ = 0.7f;
constexpr float kSteepestRampZ = 0.1f;

float asinDegrees(float x) { return std::asin(std::clamp(x, -1.0f, 1.0f)) * kDegrees; }
bool isRamp(Vec3 normal) { return normal.z > kSteepestRampZ && normal.z < kStandableNormalZ; }

}  // namespace

// A trained hand makes a 50 degree strafe in a quarter of a second. Moved with a smooth start and
// stop, that peaks at about 350 degrees per second and 4500 per second squared.
Skill cleanSkill() {
    return {.yawRate = 400, .yawAccel = 5000, .slowestStrafe = 50, .fastestStrafe = 300,
            .narrowestStrafe = 8, .widestStrafe = 26};
}

// One or two slow strafes per hop, keys that lag the mouse, and an unsteady aim.
Skill casualSkill() {
    return {.yawRate = 220, .yawAccel = 2000, .slowestStrafe = 40, .fastestStrafe = 130,
            .narrowestStrafe = 14, .widestStrafe = 32, .keyDelay = 0.03f, .paceError = 0.15f,
            .aimError = 2, .jumpError = 0.04f};
}

Slip drawSlip(const Skill& skill, Random& random) {
    Slip slip;
    slip.keyDelay = std::abs(random.normal()) * skill.keyDelay;
    slip.pace = std::max(0.5f, 1 + random.normal() * skill.paceError);
    slip.aim = random.normal() * skill.aimError;
    slip.jump = random.normal() * skill.jumpError;
    return slip;
}

// ---- View ----

void View::turnAt(float wantedRate, const Skill& skill, float dt) {
    constexpr float kResponse = 0.045f;    // seconds to reach most of a new rate
    constexpr float kAccelOnset = 0.035f;  // seconds to build up the full acceleration
    const float wanted = std::clamp((wantedRate - rate) / kResponse, -skill.yawAccel, skill.yawAccel);
    const float change = skill.yawAccel / kAccelOnset * dt;
    accel += std::clamp(wanted - accel, -change, change);
    const float before = rate;
    rate = std::clamp(rate + accel * dt, -skill.yawRate, skill.yawRate);
    accel = (rate - before) / dt;
    yaw += rate * dt;
}

void View::turnTo(float wantedYaw, float wantedRate, const Skill& skill, float dt) {
    constexpr float kEagerness = 9;  // turn rate per degree still to go
    const float missing = angleBetween(yaw, wantedYaw);
    // Slow enough to stop in time.
    const float fastest = 0.7f * std::sqrt(2 * skill.yawAccel * std::abs(missing));
    turnAt(wantedRate + std::clamp(missing * kEagerness, -fastest, fastest), skill, dt);
}

void SteadyAngle::follow(float seen, float dt) {
    constexpr float kQuickness = 14;  // per second, critically damped
    const float missing = angleBetween(angle, seen);
    angle += (rate + 2 * kQuickness * missing) * dt;
    rate += kQuickness * kQuickness * missing * dt;
}

// ---- Driver ----

void Driver::begin(const Plan& plan, const Slip& slip) {
    plan_ = plan;
    slip_ = slip;
    planTime_ = 0;
    onRampFor_ = 0;
}

Vec3 Driver::aimPoint(const Course& course, const PlayerState& player, float along) const {
    constexpr float kNearestAim = 110;
    const float ahead = along + std::max(plan_.lookahead * length2D(player.velocity), kNearestAim);
    const Vec3 forward = course.route().direction(ahead);
    return course.route().at(ahead) + Vec3{-forward.y, forward.x, 0} * plan_.sideways +
           Vec3{0, 0, onRamp() ? plan_.upwards : 0};
}

Command Driver::drive(const Course& course, const Attempt& attempt, float along) {
    const PlayerState& p = attempt.player;
    const float dt = course.config().tick;
    const Vec3 aim = aimPoint(course, p, along);
    const float bearing = headingOf(aim - p.origin) + slip_.aim;
    const float speed = length2D(p.velocity);
    const float heading = speed > 1 ? headingOf(p.velocity) : view_.yaw;

    lookingAside_ = angleBetween(bearing, view_.yaw);
    if (!onRamp()) riding_ = false;

    Command cmd;
    const bool jumping = p.onGround() && plan_.jump && planTime_ >= plan_.runTime + slip_.jump - dt / 2;
    if (p.onGround()) holdingJump_ = jumping;
    if (onRamp()) holdingJump_ = false;

    if (p.onGround() && !jumping) run(cmd, bearing, dt);
    else if (onRamp() && !p.onGround()) ride(cmd, course, p, aim, dt);
    else if (plan_.weave) strafe(cmd, heading, speed, bearing, dt);
    else glide(cmd, heading, speed, bearing, dt);

    // A player who lands ducked jumps ducked and stands up in the air, because standing up on the
    // ground blocks the jump.
    constexpr float kStandUpAfter = 0.05f;
    if (!p.onGround() && plan_.duckAfter >= 0 && sinceGround_ >= plan_.duckAfter) holdingDuck_ = true;
    else if (p.onGround() ? !jumping : sinceGround_ >= kStandUpAfter) holdingDuck_ = false;

    if (holdingJump_ && (p.onGround() || course.config().holdToHop)) cmd.buttons |= kJump;
    if (holdingDuck_) cmd.buttons |= kDuck;
    cmd.yaw = view_.yaw;
    planTime_ += dt;
    return cmd;
}

void Driver::observe(const Course& course, const Attempt& attempt, const TickEvents& events) {
    const float dt = course.config().tick;
    sinceGround_ = attempt.player.onGround() ? 0 : sinceGround_ + dt;
    sinceRamp_ += dt;
    for (uint32_t i = 0; i < events.contactCount; ++i) {
        if (!isRamp(events.contacts[i].normal)) continue;
        sinceRamp_ = 0;
        rampNormal_ = events.contacts[i].normal;
    }
    if (onRamp()) onRampFor_ += dt;
}

void Driver::run(Command& cmd, float bearing, float dt) {
    cmd.forward = 1;
    key_ = 0;
    view_.turnTo(bearing, 0, *skill_, dt);
}

int8_t Driver::pressAfterDelay(int8_t side, float dt) {
    keyWait_ = side == key_ ? 0 : keyWait_ + dt;
    if (side != key_ && keyWait_ > slip_.keyDelay) {
        key_ = side;
        keyWait_ = 0;
    }
    return key_;
}

// Swings the view from side to side with the matching key held. The flight direction follows the
// view, so the swings turn around when it has gone far enough past the bearing.
void Driver::strafe(Command& cmd, float heading, float speed, float bearing, float dt) {
    // The air key adds 30 u/s along the wish direction per tick. Turning by asin(30 / speed) per tick
    // gains the most, and turning twice as fast gains nothing.
    const float bestRate = asinDegrees(30 / std::max(speed, 30.0f)) / dt;
    const float rate = std::min(plan_.strafeRate, 0.9f * bestRate) * slip_.pace;
    const float past = angleBetween(bearing, heading) * float(turn_);
    if (past > plan_.strafeReach) turn_ = -turn_;
    view_.turnAt(float(turn_) * rate, *skill_, dt);
    constexpr float kStill = 8;  // degrees per second
    cmd.side = pressAfterDelay(std::abs(view_.rate) < kStill ? key_ : view_.rate > 0 ? -1 : 1, dt);
}

// One smooth turn towards the bearing. Lets go of the key once there.
void Driver::glide(Command& cmd, float heading, float speed, float bearing, float dt) {
    constexpr float kWorthTurning = 2;  // degrees
    const float missing = angleBetween(heading, bearing);
    if (key_ && missing * float(-key_) <= 0) key_ = 0;
    else if (!key_ && std::abs(missing) > kWorthTurning) key_ = missing > 0 ? -1 : 1;
    cmd.side = key_;
    if (!key_) return view_.turnAt(0, *skill_, dt);
    turn_ = -key_;
    const float behind = asinDegrees(30 / std::max(speed, 30.0f));
    view_.turnTo(bearing - float(turn_) * behind, 0, *skill_, dt);
}

// Holds the key into the ramp. How far the view points away from the direction of travel sets how
// hard the player pushes against the face, and with it whether they climb or sink.
void Driver::ride(Command& cmd, const Course& course, const PlayerState& p, Vec3 aim, float dt) {
    const Vec3 v = p.velocity, n = rampNormal_;
    const float speed = std::max(length(v), 1.0f), level = std::max(length2D(v), 30.0f);
    const Vec3 forward = v * (1 / speed);
    const Vec3 up = normalize(Vec3{0, 0, 1} - n * n.z);
    Vec3 across = normalize(up - forward * dot(up, forward));  // in the face, at right angles to v
    if (across == Vec3{}) across = up;
    Vec3 toAim = aim - p.origin;
    toAim = toAim - n * dot(toAim, n);
    const float distance = std::max(length(toAim), 64.0f);

    // Steer along the circle that passes through the aim.
    const float bend = 2 * speed * speed * dot(toAim, across) / (distance * distance);
    const float needed = (bend + course.config().gravity * across.z) * dt;
    const float heading = headingOf(v);
    const Vec3 right = {forward.y * speed / level, -forward.x * speed / level, 0};
    const float leverage = dot(right, across);
    const int8_t side = dot(right, n) < 0 ? 1 : -1;  // into the ramp
    const float useful = std::max(leverage * float(side), 0.15f);
    constexpr float kHardestPush = 45;
    const float push = std::clamp(needed / useful, 0.0f, kHardestPush);
    const float cap = course.config().airSpeedCap;
    if (!riding_) rideYaw_ = {view_.yaw, view_.rate};
    riding_ = true;
    rideYaw_.follow(heading + float(side) * asinDegrees((cap - push) / level), dt);
    view_.turnTo(rideYaw_.angle, rideYaw_.rate, *skill_, dt);

    // Pressing the key while the view is far off would throw away speed.
    const float current = cap - level * std::sin(angleBetween(heading, view_.yaw) / kDegrees) * float(side);
    cmd.side = pressAfterDelay(current > std::max(2 * push, 70.0f) ? int8_t(0) : side, dt);
    turn_ = -side;
}

}  // namespace bhop::bot
