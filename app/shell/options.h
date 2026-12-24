#pragma once
// The command line. Everything the game can do without a player at the keyboard.
#include <optional>
#include <string>
#include <vector>

#include "game/display.h"
#include "game/input.h"

namespace strafe {

// One part of --press.
struct Step {
    std::vector<KeyCode> keys;  // pressed together
    double seconds = 0.05;      // how long they are held, or the pause if there are none
    enum class Mouse : uint8_t { None, Turn, Move, Click, RightClick, Drag, Scroll } mouse = Mouse::None;
    float x = 0, y = 0;  // Turn: counts, spread over that time. Scroll: notches. Else points from the top left of the window
};

struct Options {
    std::string map;         // --map <path or name>: start on this map
    std::string replay;      // --replay <file>: watch it, or the run to screenshot
    std::string benchmark;   // --benchmark <replay>: measure, write --out, quit
    std::string out;
    std::string screenshot;  // --screenshot <file.png>: save one picture and quit
    uint32_t atTick = 0;     // --at-tick N: how far into the map or replay
    std::string menu;        // --menu <screen>: open this screen
    std::vector<Step> press; // --press "W+Space:2 wait:0.5 Esc": use the game through its own input events
    PixelSize size;          // --size 1920x1080: pictures of --map or --replay as on a display of that size
    std::string thumbnail;   // --thumbnail <file.png>: small picture of --map, for the map list
    double soakMinutes = 0;  // --soak <minutes>: play recorded runs and visit menus, then quit
    std::string data;        // --data <folder>: keep settings and records here instead
    std::string maps;        // --maps <folder>: look for maps here instead
    bool windowed = false;
    bool help = false;
};

// On failure returns nullopt and says what is wrong in `error`.
std::optional<std::vector<Step>> parseSteps(const std::string& text, std::string& error);
std::optional<Options> parseOptions(const std::vector<std::string>& arguments, std::string& error);
const char* usage();

}  // namespace strafe
