#pragma once
// Runs the game without a player: benchmark, soak and pictures.
#import <AppKit/AppKit.h>
#import <QuartzCore/QuartzCore.h>

#include <deque>
#include <functional>
#include <string>
#include <vector>

#include "bhop/run.h"
#include "game/game.h"
#include "shell/game_loop.h"
#import "shell/game_view.h"
#include "shell/maps.h"
#include "shell/options.h"

namespace strafe {

class Automation {
public:
    // The parts of the running app that it drives.
    struct Stage {
        const Options* options;
        const std::deque<MapEntry>* maps;
        NSWindow* window;
        SFGameView* view;
        GameLoop* loop;
        std::function<const MapEntry*(const std::string&)> find;
        std::function<void(const MapEntry&, bhop::Replay, std::function<void()> started)> playScript;
        std::function<void(const std::string& screen, std::function<void()> shown)> showMenu;
        std::function<void(const MapEntry&, std::function<void()> started)> play;
    };

    explicit Automation(Stage stage) : stage_(std::move(stage)) {}
    void run();
    void handle(const GameEvent& event);

private:
    void benchmark();
    void finishBenchmark();
    void visit();
    void press(size_t step);
    double useMouse(const Step& step);
    size_t framesIn(double seconds) const;
    void leave();
    void soakNext();
    void soakMeasured();

    struct SoakRun {
        const MapEntry* map;
        bhop::Replay run;
    };

    Stage stage_;
    bhop::Replay replay_;
    std::vector<SoakRun> soakRuns_;
    size_t soakMap_ = 0;
    double soakStart_ = 0;
    NSMutableArray* soakLog_ = [NSMutableArray new];
};

// Renders --screenshot or --thumbnail of a map or replay without opening a window. Returns the exit code.
int renderPicture(const Options& options, const std::string& mapsFolder);

}  // namespace strafe
