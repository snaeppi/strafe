#pragma once
// Cameras that are not the player's eye: the title screen flight, the chase view and free flight.
#include <memory>
#include <vector>

#include "bhop/world.h"
#include "game/motion.h"

namespace strafe {

struct CameraPose {
    bhop::Vec3 eye;
    float yaw = 0, pitch = 0;
};

// Pulls `to` back towards `from` so that the camera stays in open space.
bhop::Vec3 clearPath(const bhop::World& world, bhop::Vec3 from, bhop::Vec3 to);

// Follows the player from behind and above.
CameraPose chase(const bhop::World& world, bhop::Vec3 target, float yaw, float pitch);

// A series of slow dolly shots along the way from start to finish.
class ScenicCamera {
public:
    // `route` may be null. Without a recorded run the shots look out from the spawn points.
    ScenicCamera(const bhop::World& world, const Track* route);

    struct Frame {
        CameraPose pose;
        float fade;  // 0 clear, 1 black
    };
    Frame at(double seconds) const;
    CameraPose thumbnail() const;

    static constexpr double kShotSeconds = 14;

private:
    struct Shot {
        CameraPose from, to;
    };
    Shot shotOf(const bhop::World& world, bhop::Vec3 subject, float yaw) const;
    std::vector<Shot> shots_;
};

// Free flight for the replay viewer.
class FreeCamera {
public:
    void place(CameraPose pose) { pose_ = pose, velocity_ = {}; }
    void look(float yaw, float pitch) { pose_.yaw = yaw, pose_.pitch = pitch; }
    void move(float forward, float side, bool fast, float dt);
    const CameraPose& pose() const { return pose_; }

private:
    CameraPose pose_;
    bhop::Vec3 velocity_;
};

}  // namespace strafe
