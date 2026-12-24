#pragma once
#include <optional>
#include <string>
#include <vector>

#include "game/input.h"
#include "game/motion.h"

namespace strafe {

// Teaches the training map one step at a time. A hint appears when it applies and goes away once the
// player has done what it says.
class HintGuide {
public:
    struct Hint {
        const char* title;
        const char* text;
        std::vector<Action> keys;  // drawn as key caps with the player's own bindings
    };

    explicit HintGuide(bool holdToHop) : holdToHop_(holdToHop) {}

    void tick(const Motion& from, const Motion& to, float dt);
    void skip() { finished_ = true; }
    bool finished() const { return finished_; }
    std::optional<Hint> current() const;

private:
    enum class Step : uint8_t { Walk, Hop, Strafe, BuildSpeed, Restart, Done };
    void advance();

    bool holdToHop_;
    bool finished_ = false;
    Step step_ = Step::Walk;
    float stepTime_ = 0;
    float walked_ = 0;
    int hops_ = 0;
    float airTurn_ = 0;     // degrees turned towards the held strafe key in the air
    float surfTime_ = 0;    // seconds on ramps so far
    float surfShown_ = 0;   // seconds left to show the surf hint
};

}  // namespace strafe
