#include "bhop/movement.h"

#include <array>
#include <numbers>
#include <span>

namespace bhop {
namespace {

constexpr float kWishScale = 400;
constexpr float kWalkSpeedScale = 0.52f;
constexpr float kDuckSpeedScale = 0.34f;
constexpr float kLeaveGroundSpeed = 250;  // rising faster than this at the start of a tick
constexpr float kStayAirborneSpeed = 140;  // rising faster than this after the move
constexpr float kStandableNormalZ = 0.7f;
constexpr float kRisingSurfaceFriction = 0.25f;
constexpr float kGroundProbe = 2;
constexpr float kMargin = 1.0f / 32;    // how far short of a solid a sweep stops
constexpr float kClipSpeed = 1.0f / 32;  // left away from a surface after running into it
constexpr float kMinSnap = 1.0f / 64;   // smaller height changes are left alone when staying on ground

constexpr float kHopSpeedLimit = 1.1f * 260;  // 260 is the speed of the fastest weapon
constexpr float kStaminaCostPerSecond = 19;  // percent of speed lost per second of stamina
constexpr float kJumpStamina = 25 / kStaminaCostPerSecond;
constexpr float kStaminaDragRate = 70;

constexpr float kStandingHeight = 62, kDuckedHeight = 45;
constexpr float kStandingEye = 64, kDuckedEye = 47;
constexpr float kEyeRoom = 12;       // kept free between the eye and a ceiling
constexpr float kEyeRoomWidth = 15;  // on each side of the eye
constexpr float kAirDuckShift = (kStandingHeight - kDuckedHeight) / 2;
constexpr float kDuckTime = 0.4f, kUnduckTime = 0.2f;
constexpr float kTimerRounding = 1e-4f;

constexpr int kMaxSweeps = 4;

constexpr Aabb hullOfHeight(float height) { return {{-16, -16, 0}, {16, 16, height}}; }

bool hasLowHull(DuckPhase phase) {
    return phase == DuckPhase::Ducked || phase == DuckPhase::GoingUp;
}

// 0 = standing, 1 = ducked, linear in time.
float duckProgress(const PlayerState& state) {
    switch (state.duck) {
        case DuckPhase::Standing: return 0;
        case DuckPhase::Ducked: return 1;
        case DuckPhase::GoingDown: return 1 - state.duckTimer / kDuckTime;
        case DuckPhase::GoingUp:
        case DuckPhase::RisingBack: return state.duckTimer / kUnduckTime;
    }
    return 0;
}

// The eye above the origin where nothing is in its way.
float freeEyeHeight(const PlayerState& state) {
    const float t = duckProgress(state);
    return kStandingEye + (kDuckedEye - kStandingEye) * t * t * (3 - 2 * t);
}

// Takes away the speed into the plane and adds 1/32 u/s away from it.
Vec3 clipToPlane(Vec3 v, Vec3 normal) {
    return v + normal * (kClipSpeed - std::min(dot(v, normal), 0.0f));
}

// Where the sweeps of one tick usually stay. Only speed depends on it being right.
Aabb tickRegion(const PlayerState& state, const MoveConfig& config) {
    constexpr float kGainedSpeed = 350;  // at most a jump, a tick of gravity and a strafe
    const float travel =
        (length(state.velocity) + length(state.baseVelocity) + kGainedSpeed) * config.tick;
    const float stepping = config.stepHeight + kGroundProbe;
    const Aabb hull = hullOfHeight(kStandingHeight);
    const Vec3 around{travel, travel, travel + stepping};
    return {state.origin + hull.min - around, state.origin + hull.max + around};
}

float staminaScale(float stamina) { return (100 - stamina * kStaminaCostPerSecond) / 100; }

// Where a slide ended up and what it touched.
struct Slide {
    Vec3 origin, velocity;
    uint32_t contactCount = 0;
    std::array<Contact, kMaxSweeps> contacts;
};

// Simulates one tick. The steps are in the order of docs/movement-spec.md.
class Tick {
public:
    Tick(PlayerState& state, const Command& cmd, const MoveConfig& config, const World& world)
        : s_(state), cmd_(cmd), config_(config), near_(world, tickRegion(state, config)),
          hull_(playerHull(state.duck)) {}

    TickEvents run() {
        readWish();
        advanceTimers();
        if (s_.velocity.z > kLeaveGroundSpeed) s_.groundBrush = kNoBrush;
        if (!s_.onGround()) s_.fallSpeed = -s_.velocity.z;
        if (pressed(kDuck) || s_.duck != DuckPhase::Standing) wishSpeed_ *= kDuckSpeedScale;
        updateDuck();
        applyHalfGravity();
        s_.velocity.z += s_.baseVelocity.z * config_.tick;
        s_.baseVelocity.z = 0;
        clampVelocity();
        updateJump();
        if (s_.onGround()) {
            s_.velocity.z = 0;
            applyFriction();
            applyStaminaDrag();
            walkMove();
        } else {
            airMove();
        }
        categorizePosition();
        applyHalfGravity();
        clampVelocity();
        if (s_.onGround()) land();
        return events_;
    }

private:
    bool pressed(Button button) const { return (cmd_.buttons & button) != 0; }

    Trace sweep(Vec3 from, Vec3 to) const { return near_.sweep(hull_, from, to); }

    void readWish() {
        // Double precision rounded to float gives the same result with any correct math library.
        const double yaw = double(cmd_.yaw) * std::numbers::pi / 180;
        const Vec3 ahead{float(std::cos(yaw)), float(std::sin(yaw)), 0};
        const Vec3 right{ahead.y, -ahead.x, 0};
        const Vec3 wish = (ahead * float(cmd_.forward) + right * float(cmd_.side)) * kWishScale;
        const float maxSpeed = config_.runSpeed * (pressed(kWalk) ? kWalkSpeedScale : 1);
        wishDirection_ = normalize(wish);
        wishSpeed_ = std::min(length(wish), maxSpeed);
    }

    void advanceTimers() {
        s_.duckTimer -= config_.tick;
        if (s_.duckTimer < kTimerRounding) s_.duckTimer = 0;
        s_.stamina = std::max(s_.stamina - config_.tick, 0.0f);
    }

    void applyHalfGravity() { s_.velocity.z -= config_.gravity * config_.tick * 0.5f; }

    void clampVelocity() {
        const Vec3 limit{config_.maxVelocity, config_.maxVelocity, config_.maxVelocity};
        s_.velocity = max(min(s_.velocity, limit), -limit);
    }

    void leaveGround() { s_.groundBrush = kNoBrush; }

    void land() {
        s_.velocity.z = 0;
        if (s_.fallSpeed > 0) {
            events_.landed = true;
            events_.landSpeed = s_.fallSpeed;
        }
        s_.fallSpeed = 0;
    }

    // ---- Duck ----

    void updateDuck() {
        s_.duckHeld = pressed(kDuck);
        bool viewMoves = true;
        if (s_.duckHeld) goDown();
        else viewMoves = goUp();
        if (viewMoves) s_.eye = freeEyeHeight(s_);
        s_.eye = std::min(s_.eye, roomForEye());
    }

    void enterDuck(DuckPhase phase, float duration) {
        s_.duck = phase;
        s_.duckTimer = duration;
    }

    void goDown() {
        if (hasLowHull(s_.duck)) return enterDuck(DuckPhase::Ducked, 0);
        if (s_.duck != DuckPhase::GoingDown) enterDuck(DuckPhase::GoingDown, kDuckTime);
        if (s_.onGround() && s_.duckTimer > 0) return;
        enterDuck(DuckPhase::Ducked, 0);
        changeHull(kAirDuckShift);
    }

    // Returns false if there is no room, which starts the way up over and holds the view.
    bool goUp() {
        if (s_.duck == DuckPhase::Standing) return true;
        if (s_.duck == DuckPhase::Ducked) enterDuck(DuckPhase::GoingUp, kUnduckTime);
        // The time since the key press goes on counting, now towards the shorter way up.
        if (s_.duck == DuckPhase::GoingDown)
            enterDuck(DuckPhase::RisingBack, s_.duckTimer - (kDuckTime - kUnduckTime));
        if (!canStand()) {
            s_.duckTimer = kUnduckTime;
            return false;
        }
        if (s_.onGround() && s_.duckTimer >= kTimerRounding) return true;
        enterDuck(DuckPhase::Standing, 0);
        changeHull(-kAirDuckShift);  // also lowers a player in the air whose hull was never low
        return true;
    }

    void changeHull(float airShift) {
        if (!s_.onGround()) s_.origin.z += airShift;
        hull_ = playerHull(s_.duck);
        categorizePosition();
    }

    bool canStand() const {
        const Vec3 to = s_.origin - Vec3{0, 0, s_.onGround() ? 0 : kAirDuckShift};
        const Trace t = near_.sweep(hullOfHeight(kStandingHeight), s_.origin, to);
        return !t.startSolid && !t.hit();
    }

    // The highest eye that leaves room below the ceiling.
    float roomForEye() const {
        constexpr Aabb probe{{-kEyeRoomWidth, -kEyeRoomWidth, 0}, {kEyeRoomWidth, kEyeRoomWidth, kDuckedHeight}};
        const Vec3 highest = s_.origin + Vec3{0, 0, kStandingEye + kEyeRoom - kDuckedHeight};
        return near_.sweep(probe, s_.origin, highest).end.z - s_.origin.z + kDuckedHeight - kEyeRoom;
    }

    // ---- Jump ----

    void updateJump() {
        if (!pressed(kJump)) {
            s_.jumpHeld = false;
            return;
        }
        if (!s_.onGround()) {
            s_.jumpHeld = true;
            return;
        }
        if (s_.jumpHeld && !config_.holdToHop) return;
        s_.jumpHeld = true;
        jump();
    }

    void jump() {
        if (const float speed = length(s_.velocity); config_.limitHopSpeed && speed > kHopSpeedLimit)
            s_.velocity *= kHopSpeedLimit / speed;
        leaveGround();
        const float impulse = std::sqrt(2 * config_.gravity * config_.jumpHeight);
        s_.velocity.z = s_.duck == DuckPhase::Standing ? s_.velocity.z + impulse : impulse;
        if (config_.stamina) {
            s_.velocity.z *= staminaScale(s_.stamina);
            s_.stamina = kJumpStamina;
        }
        applyHalfGravity();
        events_.jumped = true;
    }

    // ---- Moving ----

    void applyFriction() {
        const float speed = length(s_.velocity);
        if (speed < 0.1f) return;
        const float drop =
            std::max(speed, config_.stopSpeed) * config_.friction * s_.surfaceFriction * config_.tick;
        s_.velocity *= std::max(speed - drop, 0.0f) / speed;
    }

    void applyStaminaDrag() {
        if (s_.stamina <= 0) return;
        const float scale = float(std::pow(double(staminaScale(s_.stamina)),
                                           double(config_.tick * kStaminaDragRate)));
        s_.velocity.x *= scale;
        s_.velocity.y *= scale;
    }

    void accelerate(float rate, float speedCap) {
        const float missing = std::min(wishSpeed_, speedCap) - dot(s_.velocity, wishDirection_);
        if (missing <= 0) return;
        const float gain = rate * wishSpeed_ * config_.tick * s_.surfaceFriction;
        s_.velocity += wishDirection_ * std::min(gain, missing);
    }

    void airMove() {
        accelerate(config_.airAccelerate, config_.airSpeedCap);
        commit(slide(s_.origin, s_.velocity + s_.baseVelocity));
        s_.velocity -= s_.baseVelocity;
    }

    void walkMove() {
        s_.velocity.z = 0;
        accelerate(config_.accelerate, wishSpeed_);
        s_.velocity.z = 0;
        s_.velocity += s_.baseVelocity;
        if (length(s_.velocity) < 1) {
            s_.velocity = {};
            return;
        }
        const Vec3 destination = s_.origin + s_.velocity * config_.tick;
        if (const Trace t = sweep(s_.origin, destination); t.hit())
            stepMove();
        else
            s_.origin = destination;
        s_.velocity -= s_.baseVelocity;
        stayOnGround();
    }

    // Tries the move as it is and again from one step higher, and keeps the one that got further.
    void stepMove() {
        const Vec3 rise{0, 0, config_.stepHeight + kMargin};
        const Slide low = slide(s_.origin, s_.velocity);
        Slide high = slide(sweep(s_.origin, s_.origin + rise).end, s_.velocity);
        const Trace down = sweep(high.origin, high.origin - rise);
        high.origin = down.end;
        high.velocity.z = low.velocity.z;
        const bool landed = down.normal.z >= kStandableNormalZ;
        const bool lowGotFurther =
            length2D(low.origin - s_.origin) > length2D(high.origin - s_.origin);
        commit(!landed || lowGotFurther ? low : high);
    }

    void stayOnGround() {
        const Vec3 above = sweep(s_.origin, s_.origin + Vec3{0, 0, kGroundProbe}).end;
        const Vec3 below = s_.origin - Vec3{0, 0, config_.stepHeight};
        const Trace t = sweep(above, below);
        if (t.startSolid || !t.hit() || t.fraction <= 0 || t.normal.z < kStandableNormalZ) return;
        if (std::abs(t.end.z - s_.origin.z) > kMinSnap) s_.origin = t.end;
    }

    void commit(const Slide& slide) {
        s_.origin = slide.origin;
        s_.velocity = slide.velocity;
        events_.contactCount = slide.contactCount;
        std::ranges::copy(slide.contacts, events_.contacts);
    }

    // Spends the tick moving along the velocity, bending it along every surface it meets.
    Slide slide(const Vec3 origin, const Vec3 startVelocity) const {
        Slide out{origin, startVelocity, 0, {}};
        std::array<Vec3, kMaxSweeps> planes;  // touched since the box last moved
        size_t planeCount = 0;
        Vec3 approach = startVelocity;  // the velocity that met those planes
        const float startSpeed = std::max(length(startVelocity), 1.0f);
        float timeLeft = config_.tick;
        bool moved = false;

        for (int i = 0; i < kMaxSweeps && out.velocity != Vec3{}; ++i) {
            // Aiming a little away from the surface keeps the next piece of it out of the way.
            const Vec3 aside = planeCount == 1 ? planes[0] * kMargin : Vec3{};
            const Trace t = sweep(out.origin, out.origin + out.velocity * timeLeft + aside);
            if (t.allSolid) {
                out.velocity = {};
                return out;
            }
            // Until the box has moved, being stopped within 1/32 does not count as moving. That way
            // every plane it touches is known before it sets off.
            const bool heldBack = !moved && t.hit() && length(t.end - out.origin) <= kMargin;
            if (!heldBack && t.fraction * startSpeed > kMargin) {
                out.origin = t.end;
                approach = out.velocity;
                planeCount = 0;
                moved = true;
                timeLeft -= timeLeft * t.fraction;
            }
            if (!t.hit()) return out;
            out.contacts[out.contactCount++] = {t.normal, t.brush};
            planes[planeCount++] = t.normal;
            const bool falling = !s_.onGround() && out.velocity.z < 0;
            if (falling && t.normal.z >= kStandableNormalZ && length2D(out.velocity) < 1) {
                out.velocity = {};
                return out;
            }
            if (planeCount == 1 && !s_.onGround()) {
                approach = out.velocity = clipToPlane(out.velocity, t.normal);
                continue;
            }
            out.velocity = bendAlong({planes.data(), planeCount}, approach, out.velocity);
            if (dot(out.velocity, startVelocity) <= 0) out.velocity = {};
        }
        if (!moved) out.velocity = {};
        return out;
    }

    // The velocity that keeps clear of every touched plane.
    static Vec3 bendAlong(std::span<const Vec3> planes, Vec3 approach, Vec3 velocity) {
        for (const Vec3& plane : planes) {
            const Vec3 clipped = clipToPlane(approach, plane);
            const bool clear = std::ranges::all_of(planes, [&](const Vec3& other) {
                return &other == &plane || dot(clipped, other) >= 0;
            });
            if (clear) return clipped;
        }
        if (planes.size() != 2) return {};
        const Vec3 crease = normalize(cross(planes[0], planes[1]));
        return crease * dot(crease, velocity);
    }

    // ---- Ground ----

    void categorizePosition() {
        s_.surfaceFriction = 1;
        s_.groundBrush = s_.velocity.z > kStayAirborneSpeed ? kNoBrush : findGround();
        if (s_.onGround())
            s_.velocity.z = 0;
        else if (s_.velocity.z > 0 && s_.velocity.z <= kStayAirborneSpeed)
            s_.surfaceFriction = kRisingSurfaceFriction;
    }

    uint32_t findGround() const {
        const Vec3 below = s_.origin - Vec3{0, 0, kGroundProbe};
        const Trace whole = sweep(s_.origin, below);
        if (whole.normal.z >= kStandableNormalZ) return whole.brush;
        // What the whole box does not meet, a part of it cannot meet either.
        if (!whole.hit() && !whole.startSolid) return kNoBrush;
        for (const bool east : {false, true}) {
            for (const bool north : {false, true}) {
                Aabb quarter = hull_;
                (east ? quarter.min.x : quarter.max.x) = 0;
                (north ? quarter.min.y : quarter.max.y) = 0;
                const Trace t = near_.sweep(quarter, s_.origin, below);
                if (t.normal.z >= kStandableNormalZ) return t.brush;
            }
        }
        return kNoBrush;
    }

    PlayerState& s_;
    const Command& cmd_;
    const MoveConfig& config_;
    const Vicinity near_;
    Aabb hull_;
    Vec3 wishDirection_;
    float wishSpeed_ = 0;
    TickEvents events_;
};

}  // namespace

MoveConfig preset(PresetId id) {
    MoveConfig config;
    if (id == PresetId::Stock) return config;
    config.tick = id == PresetId::Bhop ? 0.01f : 0.015f;
    config.airAccelerate = id == PresetId::Bhop ? 1000 : 150;
    config.holdToHop = true;
    config.limitHopSpeed = false;
    config.stamina = false;
    return config;
}

Aabb playerHull(DuckPhase duck) { return hullOfHeight(hasLowHull(duck) ? kDuckedHeight : kStandingHeight); }

float eyeHeight(const PlayerState& state) { return state.eye; }

TickEvents step(PlayerState& state, const Command& cmd, const MoveConfig& config, const World& world) {
    return Tick(state, cmd, config, world).run();
}

}  // namespace bhop
