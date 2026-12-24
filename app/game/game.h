#pragma once
// The game between input and picture. Lives on one thread. The shell feeds it time, input and
// requests, and draws what frame() returns.
#include <functional>
#include <memory>
#include <optional>
#include <variant>

#include "audio/mixer.h"
#include "game/camera.h"
#include "game/clock.h"
#include "game/hud_model.h"
#include "game/replay_player.h"
#include "game/session.h"
#include "game/settings.h"

namespace strafe {

// The run ended. `best` is false in practice, where nothing counts.
struct RunFinished {
    bhop::Replay replay;
    float seconds;
    std::optional<float> difference;
    bool practice;
};
// The player restarted, loaded a position or left the map. Finished or not.
struct AttemptEnded {
    bhop::Replay replay;
};
struct FinishShown {};   // the player had a moment to see the finish, time for the result screen
struct HintsFinished {};
struct ScriptFinished {};
struct PutBack {};  // to a start, a saved position, or wherever the map sends those who fall
using GameEvent = std::variant<RunFinished, AttemptEnded, FinishShown, HintsFinished, ScriptFinished, PutBack>;

struct GamePicture {
    bhop::Vec3 eye;
    float yaw = 0, pitch = 0;
    struct Figure {
        bhop::Vec3 origin;
        float yaw = 0, height = 0, opacity = 0;
    } figure;
    HudModel hud;
};

class Game {
public:
    Game(audio::Mixer& mixer, std::function<void(GameEvent)> notify);

    void apply(const Settings& settings);

    // Scenes. Each replaces the one before.
    void showTitle(std::shared_ptr<const Course> course, std::shared_ptr<const Track> route);
    void play(std::shared_ptr<const Course> course, bhop::PresetId preset, BestRun best, bool hints);
    // Plays recorded input through the full game, for measurements and screenshots.
    void playScript(std::shared_ptr<const Course> course, bhop::Replay script, BestRun best);
    void watch(std::shared_ptr<const Course> course, std::shared_ptr<const Track> track, std::string title);

    void setPaused(bool paused);
    bool paused() const { return paused_; }
    void restart();
    void setBest(BestRun best);
    void skipHints();
    // What the player has done since the last restart, if it is worth keeping.
    std::optional<bhop::Replay> attempt() const;

    void push(const InputEvent& event);
    void releaseKeys();

    // `now` is the moment the frame shows, on the same clock as the input events.
    GamePicture frame(double now);

private:
    struct Title {
        std::shared_ptr<const Course> course;
        std::optional<ScenicCamera> camera;
        double time = 0;
    };
    struct Play {
        Session session;
        TickClock clock;
        std::optional<HintGuide> hints;
        float hintAge = 0;
        const char* hintTitle = nullptr;
        std::vector<bhop::Command> script;
        size_t scriptAt = 0;
        bool scripted = false;
        float sinceFinish = -1;  // seconds, negative while no finish is waiting to be shown
        std::optional<HudModel::Difference> difference;
        float jumpAge = 0;
    };
    struct Watch {
        std::shared_ptr<const Course> course;
        ReplayPlayer player;
        FreeCamera camera;
        std::string title;
    };

    void begin();
    void putBack();
    void endAttempt();
    void tickPlay(Play& play, double tickTime);
    void act(Play& play, Action action);
    void say(std::string text, float duration = 1.8f) { message_ = HudModel::Message{std::move(text), 0, duration}; }
    void placeView(const Session& session);
    void hear(const Motion& from, const Motion& to, float tick);
    void showSpeed(const Motion& motion, float dt);
    void fillHud(HudModel& hud, const Course& course, const Motion& motion) const;
    void setSoundScene(const Motion* motion);  // null: silence

    GamePicture frameTitle(Title& title, float dt);
    GamePicture framePlay(Play& play, double now, float dt);
    GamePicture frameWatch(Watch& watch, double now, float dt);

    audio::Mixer& mixer_;
    std::function<void(GameEvent)> notify_;
    Settings settings_;
    PlayerInput input_;
    std::variant<std::monostate, Title, Play, Watch> scene_;
    bool paused_ = false;
    double last_ = -1;  // time of the previous frame, negative right after a cut or pause

    std::optional<HudModel::Message> message_;
    float shownSpeed_ = 0, speedAge_ = 0, trend_ = 0, trendFrom_ = 0;
    float stride_ = 0;     // units walked since the last footstep
    float surfHold_ = 0;   // bridges ticks in which the ramp was not touched
    float surfTilt_ = 0;
    bhop::bmap::SurfaceKind surfSurface_{};
};

}  // namespace strafe
