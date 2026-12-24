#include "shell/options.h"

#include "tests/check.h"

using namespace strafe;

namespace {
std::optional<Options> parse(std::vector<std::string> arguments) {
    std::string error;
    const auto options = parseOptions(arguments, error);
    CHECK(options.has_value() == error.empty());
    return options;
}
}  // namespace

TEST(command_lines_that_make_sense_are_accepted) {
    const auto o = parse({"--screenshot", "a.png", "--map", "surf_a", "--at-tick", "300", "-NSDocumentRevisionsDebugMode", "YES"});
    CHECK(o && o->screenshot == "a.png" && o->map == "surf_a" && o->atTick == 300);
    CHECK(parse({}));
    CHECK(parse({"--soak", "0.5"})->soakMinutes == 0.5);
    CHECK((parse({"--size", "1920x1080"})->size == PixelSize{1920, 1080}));
}

TEST(command_lines_with_mistakes_are_refused) {
    CHECK(!parse({"--mpa", "x"}));
    CHECK(!parse({"--map"}));
    CHECK(!parse({"--at-tick", "ten"}));
    CHECK(!parse({"--benchmark", "a.replay"}));
    CHECK(!parse({"--screenshot", "a.png"}));
    CHECK(!parse({"--press", "Wibble"}));
    CHECK(!parse({"--press", "click:10"}));
    CHECK(!parse({"--size", "1920"}));
    CHECK(!parse({"--size", "0x1080"}));
}

TEST(steps_describe_keys_pauses_and_the_mouse) {
    const auto o = parse({"--press", "w+space:1.5 wait:2 mouse:-400,20:0.5 click:10,20 down-arrow"});
    CHECK(o && o->press.size() == 5);
    if (!o || o->press.size() != 5) return;
    CHECK(o->press[0].keys == (std::vector<KeyCode>{0x0D, 0x31}) && o->press[0].seconds == 1.5);
    CHECK(o->press[1].keys.empty() && o->press[1].seconds == 2);
    CHECK(o->press[2].mouse == Step::Mouse::Turn && o->press[2].x == -400 && o->press[2].y == 20 && o->press[2].seconds == 0.5);
    CHECK(o->press[3].mouse == Step::Mouse::Click && o->press[3].x == 10 && o->press[3].y == 20);
    CHECK(o->press[4].keys == std::vector<KeyCode>{0x7D});
}
