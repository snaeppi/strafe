#pragma once
// What the heads-up display shows this frame. The game fills it in, the shell draws it.
#include <optional>
#include <string>
#include <vector>

#include "bhop/run.h"
#include "game/hints.h"
#include "game/input.h"
#include "game/strafe_meter.h"

namespace strafe {

struct HudModel {
    struct Difference {
        float seconds;
        float age;  // seconds since it appeared
    };
    struct Message {
        std::string text;
        float age;
        float duration;
    };
    struct Playback {
        double position, length;     // ticks
        std::vector<double> marks;   // start, checkpoints and finish
        float speed;
        bool playing;
        const char* view;
        const char* title;
    };

    bool visible = false;
    float speed = 0;
    float trend = 0;  // change of speed, units per second per second
    float seconds = 0;
    bhop::RunPhase phase = bhop::RunPhase::Idle;
    bool practice = false;
    std::string stage;  // where on the map, may be empty
    int8_t forward = 0, side = 0;
    uint8_t buttons = 0;
    bool firstPerson = true;
    std::optional<Difference> difference;
    std::optional<Message> message;
    std::optional<HintGuide::Hint> hint;
    float hintAge = 0;
    StrafeMeter::Jump jump;
    std::optional<Playback> playback;
    float fade = 0;  // black over everything, for cuts between camera shots
};

}  // namespace strafe
