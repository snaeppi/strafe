#include "game/display.h"

#include <cmath>

#include "tests/check.h"

using namespace strafe;

namespace {

constexpr PanelShape kBuiltIn{{3024, 1964}, 64}, kFullHd{{1920, 1080}}, kUltrawide{{3440, 1440}}, k4K{{3840, 2160}}, kOldSquare{{1600, 1200}};

DisplayMode mode(int width, int height, double rate) { return {{width, height}, {width, height}, rate}; }

double aspect(PixelSize s) { return double(s.width) / s.height; }

}  // namespace

TEST(the_default_picture_is_the_panel_pixel_by_pixel) {
    for (const PanelShape& p : {kBuiltIn, kFullHd, kUltrawide, k4K, kOldSquare}) {
        const PictureLayout l = layOut(p, {});
        CHECK(l.size == p.pixels && l.shown == p.pixels && l.x == 0 && l.y == 0);
    }
}

TEST(the_game_draws_what_the_display_gets_to_see) {
    const PixelSize builtIn{3024, 1964}, k4K{3840, 2160};
    CHECK(panelPixels(builtIn, {3024, 1964}, true) == builtIn);
    CHECK(panelPixels(builtIn, {3600, 2338}, true) == builtIn);  // "More Space" and "Larger Text"
    CHECK(panelPixels(builtIn, {2294, 1490}, true) == builtIn);
    CHECK(panelPixels(k4K, {5120, 2880}, false) == k4K);
    CHECK((panelPixels(builtIn, {3024, 1890}, true) == PixelSize{3024, 1890}));  // the desktop ends below the notch
    CHECK((panelPixels(k4K, {1920, 1080}, false) == PixelSize{1920, 1080}));
    CHECK((panelPixels({}, {1920, 1080}, false) == PixelSize{1920, 1080}));  // no native mode is named
}

TEST(bars_put_the_picture_below_the_notch) {
    for (const Aspect a : {Aspect::Ratio16x10, Aspect::Ratio16x9, Aspect::Ratio4x3}) {
        const PictureLayout l = layOut(kBuiltIn, {.aspect = a});
        CHECK(l.y >= kBuiltIn.notch);
        CHECK(l.y + l.shown.height <= 1964 && l.x >= 0 && l.x + l.shown.width <= 3024);
        CHECK(l.size == l.shown);  // as many pixels as fit, none scaled
    }
    const PictureLayout l = layOut(kFullHd, {.aspect = Aspect::Ratio4x3});
    CHECK((l == PictureLayout{.size = {1440, 1080}, .x = 240, .y = 0, .shown = {1440, 1080}}));
}

TEST(a_picture_with_bars_keeps_its_shape_at_every_size) {
    for (const PanelShape& p : {kBuiltIn, kFullHd, kUltrawide, k4K, kOldSquare})
        for (const Aspect a : {Aspect::Display, Aspect::Ratio16x10, Aspect::Ratio16x9, Aspect::Ratio4x3})
            for (const PixelSize size : pictureSizes(p, a, false)) {
                const PictureLayout l = layOut(p, {.aspect = a, .height = float(size.height)});
                CHECK(l.size == size);
                CHECK(std::abs(aspect(l.size) / aspect(l.shown) - 1) < 0.003);
            }
}

TEST(stretched_fills_the_panel_with_a_narrower_picture) {
    const PictureLayout l = layOut(kFullHd, {.aspect = Aspect::Ratio4x3, .height = 960, .stretched = true});
    CHECK((l.size == PixelSize{1280, 960}));
    CHECK((l.shown == PixelSize{1920, 1080}));
    CHECK((layOut(kBuiltIn, {.aspect = Aspect::Ratio4x3, .stretched = true}).size == PixelSize{2619, 1964}));  // beside the notch too
    CHECK((layOut(kFullHd, {.stretched = true}) == layOut(kFullHd, {})));  // nothing to stretch
}

TEST(sizes_are_the_ones_players_know_and_never_larger_than_the_panel) {
    CHECK((pictureSizes(k4K, Aspect::Display, false) == std::vector<PixelSize>{{3840, 2160}, {3200, 1800}, {2560, 1440}, {1920, 1080}, {1600, 900}, {1280, 720}}));
    CHECK((pictureSizes(kFullHd, Aspect::Ratio4x3, false) == std::vector<PixelSize>{{1440, 1080}, {1280, 960}, {1024, 768}}));
    CHECK((pictureSizes(kUltrawide, Aspect::Ratio16x9, false).front() == PixelSize{2560, 1440}));
    CHECK((pictureSizes(kOldSquare, Aspect::Ratio16x9, false).front() == PixelSize{1600, 900}));
}

TEST(a_size_of_another_display_becomes_the_nearest_one) {
    CHECK((layOut(kFullHd, {.height = 1440}).size == PixelSize{1920, 1080}));
    CHECK((layOut(kUltrawide, {.height = 1050}).size.height == 1080));
}

TEST(rates_are_those_of_the_current_size) {
    // As macOS lists them for the built-in display.
    const std::vector<DisplayMode> modes{mode(1512, 982, 120), mode(1512, 982, 60), mode(1512, 982, 59.94), mode(1512, 982, 50),
                                         mode(1512, 982, 48), mode(1512, 982, 47.95), mode(1280, 800, 100)};
    CHECK((refreshRates(modes, modes[0]) == std::vector<double>{120, 60}));
    const std::vector<DisplayMode> tv{mode(1920, 1080, 30), mode(1920, 1080, 24)};
    CHECK((refreshRates(tv, tv[0]) == std::vector<double>{30}));  // nothing better
}

TEST(a_desktop_slower_than_the_display_is_switched) {
    const std::vector<DisplayMode> modes{mode(2560, 1440, 59.95), mode(2560, 1440, 143.98), mode(2560, 1440, 120), mode(1920, 1080, 240)};
    const RateChoice best = chooseRate(modes, modes[0], 0);
    CHECK(best.rate == 143.98);
    CHECK(best.mode && best.mode->rate == 143.98 && best.mode->pixels == modes[0].pixels);
    CHECK(!chooseRate(modes, modes[1], 0).mode);     // it runs at that rate already
    CHECK(chooseRate(modes, modes[1], 120).mode);    // 144 Hz cannot show 120 evenly
    CHECK(chooseRate(modes, modes[1], 165).rate == 143.98);  // chosen on another display
}

TEST(a_rate_that_divides_the_current_one_needs_no_switch) {
    const std::vector<DisplayMode> modes{mode(1512, 982, 120), mode(1512, 982, 100), mode(1512, 982, 60)};
    const RateChoice half = chooseRate(modes, modes[0], 60);
    CHECK(half.rate == 60 && !half.mode);
    CHECK(chooseRate(modes, modes[0], 100).mode);
}

TEST(new_picture_settings_are_kept_or_go_back) {
    const PictureChoice old{.height = 1080}, next{.aspect = Aspect::Ratio4x3, .height = 960};
    PictureTrial trial(old);
    trial.edit(next);
    CHECK(trial.edited() && trial.used() == old);
    trial.use();
    CHECK(!trial.edited() && trial.used() == next && trial.kept() == old);
    trial.goBack();
    CHECK(trial.used() == old && trial.shown() == old);
    trial.edit(next);
    trial.use();
    trial.keep();
    CHECK(trial.kept() == next && trial.shown() == next);
}
