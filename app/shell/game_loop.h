#pragma once
// The game thread: one frame per display refresh, driven by CAMetalDisplayLink.
#import <QuartzCore/QuartzCore.h>

#include <atomic>
#include <functional>
#include <memory>
#include <string>
#include <vector>

#include "game/display.h"
#include "game/frame_stats.h"
#include "game/game.h"

namespace strafe {

class GameLoop {
public:
    // `notify` is called on the main thread.
    GameLoop(CAMetalLayer* layer, audio::Mixer& mixer, std::function<void(GameEvent)> notify);
    ~GameLoop();

    // All of these are called on the main thread.
    void start();
    // Ends the game thread. Returns what the player was doing, see Game::attempt.
    std::optional<bhop::Replay> stop();
    void post(std::function<void(Game&)> work);  // runs on the game thread before its next frame
    void setSettings(const Settings& settings);
    void setDrawable(const Drawable& drawable);
    void setHeadroom(float headroom) { headroom_ = headroom; }  // what the display can show now, 1 = SDR
    void setIdle(bool idle);          // fewer frames while a menu covers a still picture
    void setSuspended(bool suspended);  // no frames at all, for sleep and hidden windows
    // Refreshes of the display that each picture stays, because the graphics chip cannot fill them all.
    int refreshesPerFrame() const { return refreshesPerFrame_; }

    // Any thread.
    void input(const InputEvent& event);

    // Loads the map for drawing on the game thread, unless it is already there, then runs `ready` on
    // the game thread, or `failed` on the main thread.
    void loadMap(const std::string& path, std::function<void(Game&)> ready, std::function<void(std::string)> failed);

    void record(size_t frames);  // starts to collect FrameRecords
    std::vector<FrameRecord> takeRecords();

private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
    std::atomic<float> headroom_{1};
    std::atomic<int> refreshesPerFrame_{1};
};

}  // namespace strafe
