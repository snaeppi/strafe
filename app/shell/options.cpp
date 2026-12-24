#include "shell/options.h"

#include <cstdlib>
#include <functional>
#include <map>
#include <sstream>

namespace strafe {
namespace {

bool number(const std::string& text, double lo, double& value) {
    char* end = nullptr;
    value = strtod(text.c_str(), &end);
    return !text.empty() && *end == 0 && value >= lo && value < 1e9;
}

bool pair(const std::string& text, char between, float& first, float& second) {
    const size_t middle = text.find(between);
    if (middle == std::string::npos) return false;
    char* end = nullptr;
    first = strtof(text.c_str(), &end);
    if (end != text.c_str() + middle) return false;
    second = strtof(text.c_str() + middle + 1, &end);
    return end != text.c_str() + middle + 1 && *end == 0;
}

const std::map<std::string, Step::Mouse> kMouse = {
    {"mouse", Step::Mouse::Turn}, {"hover", Step::Mouse::Move}, {"click", Step::Mouse::Click},
    {"right-click", Step::Mouse::RightClick}, {"drag", Step::Mouse::Drag}, {"scroll", Step::Mouse::Scroll}};

// "W+Space:1.5" holds two keys, "wait:2" pauses, "mouse:400,0:1" turns, "click:200,300" clicks.
std::optional<Step> parseStep(const std::string& text) {
    std::vector<std::string> parts;
    std::stringstream stream(text);
    for (std::string part; std::getline(stream, part, ':');) parts.push_back(part);
    if (parts.empty()) return std::nullopt;
    Step step;
    const std::string what = parts.front();
    if (const auto mouse = kMouse.find(what); mouse != kMouse.end()) {
        step.mouse = mouse->second;
        if (parts.size() < 2 || !pair(parts[1], ',', step.x, step.y)) return std::nullopt;
        parts.erase(parts.begin());
    } else if (what != "wait") {
        std::stringstream names(what);
        for (std::string name; std::getline(names, name, '+');) {
            const std::optional<KeyCode> key = keyNamed(name);
            if (!key) return std::nullopt;
            step.keys.push_back(*key);
        }
    }
    if (parts.size() > 2 || (parts.size() == 2 && !number(parts[1], 0, step.seconds))) return std::nullopt;
    return step;
}

}  // namespace

std::optional<std::vector<Step>> parseSteps(const std::string& text, std::string& error) {
    std::vector<Step> steps;
    std::stringstream stream(text);
    for (std::string word; stream >> word;) {
        const std::optional<Step> step = parseStep(word);
        if (!step) {
            error = "--press does not know " + word;
            return std::nullopt;
        }
        steps.push_back(*step);
    }
    return steps;
}

std::optional<Options> parseOptions(const std::vector<std::string>& arguments, std::string& error) {
    Options o;
    std::string press;
    const std::map<std::string, std::string*> texts = {
        {"--map", &o.map}, {"--replay", &o.replay}, {"--benchmark", &o.benchmark}, {"--out", &o.out},
        {"--screenshot", &o.screenshot}, {"--menu", &o.menu}, {"--thumbnail", &o.thumbnail}, {"--press", &press}, {"--data", &o.data}, {"--maps", &o.maps}};
    for (size_t i = 0; i < arguments.size(); ++i) {
        const std::string& name = arguments[i];
        if (name == "--windowed") { o.windowed = true; continue; }
        if (name == "--help" || name == "-h") { o.help = true; continue; }
        // The system adds arguments of its own, such as -NSDocumentRevisionsDebugMode YES.
        if (name.starts_with("-NS") || name.starts_with("-Apple")) { ++i; continue; }

        const auto text = texts.find(name);
        if (text == texts.end() && name != "--at-tick" && name != "--soak" && name != "--size") {
            error = "unknown option " + name;
            return std::nullopt;
        }
        if (i + 1 == arguments.size()) {
            error = name + " needs a value";
            return std::nullopt;
        }
        const std::string& value = arguments[++i];
        if (text != texts.end()) {
            *text->second = value;
            continue;
        }
        if (name == "--size") {
            float width = 0, height = 0;
            if (!pair(value, 'x', width, height) || width < 1 || height < 1 || width > 16384 || height > 16384) {
                error = "--size needs a width and a height, for example 1920x1080";
                return std::nullopt;
            }
            o.size = {int(width), int(height)};
            continue;
        }
        double v = 0;
        if (!number(value, 0, v)) {
            error = name + " needs a number, not " + value;
            return std::nullopt;
        }
        if (name == "--soak") o.soakMinutes = v;
        else o.atTick = uint32_t(v);
    }
    if (!o.benchmark.empty() && o.out.empty()) error = "--benchmark needs --out <stats.json>";
    if (!o.thumbnail.empty() && o.map.empty()) error = "--thumbnail needs --map";
    if (!o.screenshot.empty() && o.map.empty() && o.replay.empty() && o.menu.empty()) error = "--screenshot needs --map, --replay or --menu";
    if (const auto steps = parseSteps(press, error)) o.press = *steps;
    if (!error.empty()) return std::nullopt;
    return o;
}

const char* usage() {
    return "  --map <path or name>            start on this map\n"
           "  --replay <file>                 watch a replay\n"
           "  --benchmark <replay> --out <f>  play a replay full screen, write frame statistics, quit\n"
           "  --screenshot <file.png>         with --map or --replay: the picture at --at-tick N\n"
           "                                  with --menu: that screen\n"
           "  --size <width>x<height>         pretend a display of this size, only without --menu\n"
           "  --menu <screen>                 title, maps, settings, settings-video, settings-audio,\n"
           "                                  settings-hud, settings-game, pause, finish, replay\n"
           "  --press <steps>                 press keys, for example \"Down-Arrow Return wait:2 W+Space:1\n"
           "                                  mouse:400,0:1\", then take --screenshot and quit. In menus also\n"
           "                                  hover:x,y click:x,y right-click:x,y drag:x,y (from where the\n"
           "                                  pointer is) and scroll:0,notches. They move the real pointer\n"
           "  --thumbnail <file.png>          small picture of --map for the map list\n"
           "  --soak <minutes>                play recorded runs and visit menus, then quit\n"
           "  --data <folder>                 use another folder for settings and records\n"
           "  --maps <folder>                 use another folder of maps\n"
           "  --windowed                      do not use the full screen\n"
           "\n"
           "Only as the first option:\n"
           "  --import <map> ...              add community maps, for example surf_kitsune. Needs Blender.\n"
           "                                  --import --help says more\n"
           "  --pack <map> <packed> <cache>   turn the folder of a built map into the form the game ships\n";
}

}  // namespace strafe
