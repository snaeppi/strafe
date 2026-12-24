#pragma once
// One player on one map: the run, practice positions, splits and the comparison with the best run.
#include <memory>
#include <optional>
#include <string>

#include "bhop/run.h"
#include "bhop/world.h"
#include "game/motion.h"
#include "game/stages.h"
#include "game/strafe_meter.h"

namespace strafe {

struct Course {
    std::string name;   // folder and file name
    std::string path;   // of the .bmap
    std::string title;
    bhop::PresetId preset;
    bhop::World world;
    StageNames stages;

    uint32_t stageCount() const { return world.data().meta.stageCount; }
};
std::shared_ptr<const Course> loadCourse(const std::string& path, std::string& error, StageNames stages = {});

// The run to beat. Without a track if its recording does not end with this time on the map as it is
// now, because the map has changed since, or if there is no recording.
struct BestRun {
    uint32_t ticks = 0;  // 0 if the map was never finished
    std::shared_ptr<const Track> track;
};

struct SessionEvents {
    bool started = false;
    bool finished = false;
    bool reset = false;   // the price of a mistake
    bool turned = false;  // look towards facing() now
    std::optional<uint32_t> checkpoint;
    std::optional<float> difference;  // to the best run in seconds, at a checkpoint or the finish
};

class Session {
public:
    Session(std::shared_ptr<const Course> course, bhop::PresetId preset);

    void setBest(BestRun best) { best_ = std::move(best); }
    const BestRun& best() const { return best_; }

    SessionEvents tick(const bhop::Command& cmd);
    void restart();
    void restartStage();
    void savePosition();
    bool hasSavedPosition() const { return saved_.has_value(); }
    bool loadPosition();  // false if nothing was saved. Turns the run into practice.

    const Course& course() const { return *course_; }
    bhop::PresetId preset() const { return preset_; }
    const bhop::MoveConfig& config() const { return run_->config(); }
    const Motion& previous() const { return previous_; }
    const Motion& current() const { return current_; }
    const StrafeMeter& meter() const { return meter_; }
    float stairOffset(float alpha) const { return stairs_.offset(alpha); }
    bool practice() const { return practice_; }
    float seconds() const { return run_->seconds(); }

    // Where the player should look after a restart, a loaded position or an event that turned the view.
    float facing() const { return facing_; }
    float facingPitch() const { return facingPitch_; }

    // Where the best run was at the same time on the clock, if it was still going.
    struct GhostPose {
        bhop::Vec3 origin;
        float yaw, height;
    };
    std::optional<GhostPose> ghost(float alpha) const;

    bhop::Replay replay() const;  // everything since the last restart, finished or not

private:
    struct SavedPosition {
        bhop::Run run;
        Motion motion;
    };
    void placed();  // the player was moved, start looking from there

    std::shared_ptr<const Course> course_;
    bhop::PresetId preset_;
    std::optional<bhop::Run> run_;
    std::optional<SavedPosition> saved_;
    BestRun best_;
    Motion previous_, current_;
    StrafeMeter meter_;
    StairSmoother stairs_;
    bhop::PlayerState atRest_;  // the player some time after a restart without any input
    float facing_ = 0, facingPitch_ = 0;
    bool practice_ = false;
};

}  // namespace strafe
