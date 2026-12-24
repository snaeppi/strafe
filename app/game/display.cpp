#include "game/display.h"

#include <algorithm>
#include <cmath>
#include <cstdio>

namespace strafe {
namespace {

double ratioOf(PixelSize s) { return double(s.width) / double(s.height); }

double ratioOf(Aspect aspect, PixelSize panel) {
    switch (aspect) {
        case Aspect::Display: return ratioOf(panel);
        case Aspect::Ratio16x10: return 16.0 / 10;
        case Aspect::Ratio16x9: return 16.0 / 9;
        case Aspect::Ratio4x3: return 4.0 / 3;
    }
    return 1;
}

bool isNear(double a, double b, double share) { return std::abs(a - b) <= share * b; }

// The sizes players know for each ratio.
std::span<const int> usualHeights(double ratio) {
    static constexpr int k16x9[] = {2160, 1800, 1440, 1080, 900, 720}, k16x10[] = {2400, 1800, 1600, 1200, 1050, 900, 800},
                         k4x3[] = {1920, 1440, 1200, 1080, 960, 768}, kOther[] = {1800, 1600, 1440, 1200, 1080, 900, 720};
    if (isNear(ratio, 16.0 / 9, 0.01)) return k16x9;
    if (isNear(ratio, 16.0 / 10, 0.01)) return k16x10;
    if (isNear(ratio, 4.0 / 3, 0.01)) return k4x3;
    return kOther;
}

PixelSize fit(PixelSize area, double ratio) {
    if (isNear(ratioOf(area), ratio, 1e-9)) return area;
    if (ratioOf(area) > ratio) return {int(std::lround(area.height * ratio)), area.height};
    return {area.width, int(std::lround(area.width / ratio))};
}

// Bars leave the rows beside the camera black. A picture that fills the panel uses them.
PixelSize largest(const PanelShape& panel, Aspect aspect, bool stretched) {
    if (aspect == Aspect::Display) return panel.pixels;
    return fit({panel.pixels.width, panel.pixels.height - (stretched ? 0 : panel.notch)}, ratioOf(aspect, panel.pixels));
}

}  // namespace

PixelSize panelPixels(PixelSize native, PixelSize mode, bool builtIn) {
    const bool sameShape = native.height > 0 && isNear(ratioOf(native), ratioOf(mode), 0.005);
    return sameShape && (builtIn || native.height <= mode.height) ? native : mode;
}

std::vector<PixelSize> pictureSizes(const PanelShape& panel, Aspect aspect, bool stretched) {
    std::vector<PixelSize> sizes{largest(panel, aspect, stretched)};
    const double ratio = ratioOf(aspect, panel.pixels);
    for (const int height : usualHeights(ratio))
        if (height < 0.98 * sizes.front().height) sizes.push_back({2 * int(std::lround(height * ratio / 2)), height});
    return sizes;
}

size_t nearestSize(std::span<const PixelSize> sizes, float height) {
    if (height <= 0) return 0;
    const auto best = std::ranges::min_element(sizes, {}, [&](PixelSize s) { return std::abs(float(s.height) - height); });
    return size_t(best - sizes.begin());
}

PictureLayout layOut(const PanelShape& panel, const PictureChoice& choice) {
    const std::vector<PixelSize> sizes = pictureSizes(panel, choice.aspect, choice.stretched);
    PictureLayout layout{.size = sizes[nearestSize(sizes, choice.height)], .shown = panel.pixels};
    if (choice.aspect != Aspect::Display && !choice.stretched) {
        layout.shown = sizes.front();
        layout.x = (panel.pixels.width - layout.shown.width) / 2;
        layout.y = panel.notch + (panel.pixels.height - panel.notch - layout.shown.height) / 2;
    }
    return layout;
}

Drawable drawableFor(const PanelShape& panel, const PictureChoice& choice, double refreshRate, double frameRate) {
    const PictureLayout picture = layOut(panel, choice);
    return {.pixels = panel.pixels, .picture = picture, .safeTop = std::max(panel.notch - picture.y, 0), .refreshRate = refreshRate, .frameRate = frameRate};
}

std::vector<double> refreshRates(std::span<const DisplayMode> modes, const DisplayMode& current) {
    std::vector<double> all{current.rate};
    for (const DisplayMode& m : modes)
        if (m.points == current.points && m.pixels == current.pixels && m.rate > 0) all.push_back(m.rate);
    std::ranges::sort(all, std::greater{});
    std::vector<double> rates;
    for (const double rate : all) {
        const bool known = !rates.empty() && isNear(rate, rates.back(), 0.002);
        if (!known && (rates.empty() || rate > 59)) rates.push_back(rate);
    }
    return rates;
}

size_t nearestRate(std::span<const double> rates, float wanted) {
    if (wanted <= 0) return 0;
    const auto best = std::ranges::min_element(rates, {}, [&](double r) { return std::abs(r - double(wanted)); });
    return size_t(best - rates.begin());
}

RateChoice chooseRate(std::span<const DisplayMode> modes, const DisplayMode& current, float wanted) {
    const std::vector<double> rates = refreshRates(modes, current);
    const double rate = rates[nearestRate(rates, wanted)];
    // A display at 120 Hz shows 60 pictures a second as evenly as one at 60 Hz.
    const double refreshes = std::round(current.rate / rate);
    if (refreshes >= 1 && isNear(current.rate / refreshes, rate, 0.002)) return {current.rate / refreshes, std::nullopt};
    return {rate, DisplayMode{current.points, current.pixels, rate}};
}

std::string sizeText(PixelSize size) { return std::to_string(size.width) + " \u00D7 " + std::to_string(size.height); }

std::string rateText(double rate) {
    char text[24];
    // 143.98 is 144 to everyone, but 59.94 is not 60 if both are offered elsewhere.
    snprintf(text, sizeof text, std::abs(rate - std::round(rate)) < 0.055 ? "%.0f Hz" : "%.2f Hz", rate);
    return text;
}

}  // namespace strafe
