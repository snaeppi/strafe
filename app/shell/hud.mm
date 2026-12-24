#include "shell/hud.h"

#include <algorithm>
#include <cmath>

#include "game/format.h"

namespace strafe {
namespace {

constexpr float kDesignHeight = 982;
constexpr float kSpeedLine = 0.806f;  // baseline of the speed readout, from the top
constexpr float kPlaybackBar = 110;    // height of the bar of the replay view, with the gap below it

float linear(int channel) {
    const float c = float(channel) / 255;
    return c <= 0.04045f ? c / 12.92f : std::pow((c + 0.055f) / 1.055f, 2.4f);
}

// 0 to 1 over the first moments, back to 0 at the end.
float envelope(float age, float duration, float in = 0.12f, float out = 0.45f) {
    return std::clamp(std::min(age / in, (duration - age) / out), 0.0f, 1.0f);
}

std::string percent(float share) { return std::to_string(int(std::lround(share * 100))) + "%"; }

std::string shortKey(const Bindings& bindings, Action action, const char* fallback) {
    const auto keys = bindings.keys(action);
    if (keys.empty()) return fallback;
    const std::string name = keyName(keys.front());
    return name.size() <= 2 ? name : fallback;
}

std::vector<std::string> wrap(GlyphAtlas& atlas, Font font, const std::string& text, float width) {
    std::vector<std::string> lines{""};
    size_t at = 0;
    while (at < text.size()) {
        const size_t space = std::min(text.find(' ', at), text.size());
        const std::string word = text.substr(at, space - at), longer = lines.back().empty() ? word : lines.back() + " " + word;
        if (!lines.back().empty() && atlas.measure(font, longer).width > width) lines.push_back(word);
        else lines.back() = longer;
        at = space + 1;
    }
    return lines;
}

}  // namespace

const Hud::Color Hud::kChalk{linear(0xF5), linear(0xF7), linear(0xF8)};
const Hud::Color Hud::kInk{linear(0x0D), linear(0x1B), linear(0x2A)};
const Hud::Color Hud::kAmber{linear(0xFF), linear(0xB2), linear(0x1A)};
const Hud::Color Hud::kAhead{linear(0x5B), linear(0xE3), linear(0xA8)};
const Hud::Color Hud::kBehind{linear(0xFF), linear(0x7D), linear(0x6B)};

float Hud::text(Font font, const std::string& s, float x, float y, Color c, float alpha, Align align, float halo) {
    const float width = atlas_->measure(font, s).width;
    if (alpha <= 0.004f) return width / unit_;
    float left = left_ + x * unit_;
    if (align == Align::Centre) left -= width / 2;
    if (align == Align::Right) left -= width;
    const float color[4] = {c.r * alpha, c.g * alpha, c.b * alpha, alpha};
    atlas_->draw(quads_, font, s, left, top_ + y * unit_, color, halo);
    return width / unit_;
}

void Hud::box(float x, float y, float width, float height, Color c, float alpha, float radius) {
    if (alpha <= 0.004f) return;
    // Whole pixels keep the edges sharp.
    const float left = std::round(x * unit_), top = std::round(y * unit_);
    quads_.push_back({.rect = {left_ + left, top_ + top, std::max(1.0f, std::round((x + width) * unit_) - left), std::max(1.0f, std::round((y + height) * unit_) - top)},
                      .uv = {}, .color = {c.r * alpha, c.g * alpha, c.b * alpha, alpha}, .cornerRadius = radius * unit_});
}

void Hud::keyCap(const std::string& name, float x, float y, float width, bool down, float alpha) {
    constexpr float kSize = 24;
    if (down) box(x, y, width, kSize, kChalk, 0.95f * alpha, 5);
    else box(x, y, width, kSize, kInk, 0.62f * alpha, 5);
    const float cap = atlas_->measure(Font::Key, name).capHeight / unit_;
    text(Font::Key, name, x + width / 2, y + (kSize + cap) / 2, down ? kInk : kChalk, (down ? 1 : 0.85f) * alpha, Align::Centre, 0);
}

void Hud::speed(const HudModel& m) {
    const float x = width_ / 2;
    text(Font::Speed, std::to_string(int(std::lround(m.speed))), x, speedLine_, kChalk, 1);
    // A line below grows with the rate at which speed is won or lost.
    const float rate = std::clamp(std::abs(m.trend) / 500, 0.0f, 1.0f);
    const float width = 96 * std::sqrt(rate);
    box(x - 48, speedLine_ + 11, 96, 2.5f, kInk, 0.35f, 1.25f);
    if (rate > 0.02f) box(x - width / 2, speedLine_ + 11, width, 2.5f, m.trend > 0 ? kAhead : kBehind, 1, 1.25f);
}

void Hud::timer(const HudModel& m, float top, bool compare) {
    const float x = width_ / 2, baseline = top + 30;
    const bool running = m.phase == bhop::RunPhase::Running, finished = m.phase == bhop::RunPhase::Finished;
    text(Font::Timer, formatTime(m.seconds, finished ? 3 : 2), x, baseline, finished && !m.practice ? kAmber : kChalk, running || finished ? 1 : 0.8f);

    const std::string label = m.phase == bhop::RunPhase::Armed ? "Leave the start to begin" : m.stage;
    if (m.practice) {
        const float width = atlas_->measure(Font::Label, "Practice").width / unit_ + 20;
        box(x - width / 2, baseline + 8, width, 20, kAmber, 1, 4);
        text(Font::Label, "Practice", x, baseline + 22.5f, kInk, 1, Align::Centre, 0);
    } else if (!label.empty()) {
        const float width = atlas_->measure(Font::Label, label).width / unit_ + 20;
        box(x - width / 2, baseline + 8, width, 20, kInk, 0.62f, 4);  // white on white clouds could not be read
        text(Font::Label, label, x, baseline + 22.5f, kChalk, 0.95f, Align::Centre, 0);
    }

    if (compare && m.difference) {
        const float alpha = finished ? 1 : envelope(m.difference->age, 3);
        const float s = m.difference->seconds;
        text(Font::Timer, formatDifference(s, finished ? 3 : 2), x, speedLine_ - 70, std::abs(s) < 1e-6f ? kChalk : s < 0 ? kAhead : kBehind, alpha);
    }
}

void Hud::keys(const HudModel& m, const Bindings& b) {
    constexpr float kSize = 24, kGap = 4, kWide = 52;
    const float x = width_ / 2 - kSize / 2, top = speedLine_ + 30, row = top + kSize + kGap;
    keyCap(shortKey(b, Action::Forward, "\u2191"), x, top, kSize, m.forward > 0, 1);
    keyCap(shortKey(b, Action::Left, "\u2190"), x - kSize - kGap, row, kSize, m.side < 0, 1);
    keyCap(shortKey(b, Action::Back, "\u2193"), x, row, kSize, m.forward < 0, 1);
    keyCap(shortKey(b, Action::Right, "\u2192"), x + kSize + kGap, row, kSize, m.side > 0, 1);
    keyCap("Duck", x - kSize - 2 * kGap - kWide, row, kWide, m.buttons & bhop::kDuck, 1);
    keyCap("Jump", x + 2 * kSize + 2 * kGap, row, kWide, m.buttons & bhop::kJump, 1);
}

void Hud::crosshair(int style) {
    const float x = width_ / 2, y = height_ / 2, edge = 1 / unit_;
    if (style == 2) {
        box(x - 2.5f, y - 2.5f, 5, 5, kInk, 0.55f, 2.5f);
        box(x - 1.5f, y - 1.5f, 3, 3, kChalk, 1, 1.5f);
        return;
    }
    constexpr float kGap = 4, kLength = 7, kThick = 1;
    const float bars[4][4] = {{x - kGap - kLength, y - kThick / 2, kLength, kThick}, {x + kGap, y - kThick / 2, kLength, kThick},
                              {x - kThick / 2, y - kGap - kLength, kThick, kLength}, {x - kThick / 2, y + kGap, kThick, kLength}};
    for (const auto& b : bars) box(b[0] - edge, b[1] - edge, b[2] + 2 * edge, b[3] + 2 * edge, kInk, 0.5f);
    for (const auto& b : bars) box(b[0], b[1], b[2], b[3], kChalk, 1);
}

void Hud::hint(const HudModel& m, const Bindings& bindings) {
    const float alpha = std::clamp((m.hintAge - 0.15f) / 0.3f, 0.0f, 1.0f);
    const std::vector<std::string> lines = wrap(*atlas_, Font::Text, m.hint->text, 400 * unit_);
    std::vector<std::string> caps;
    for (const Action a : m.hint->keys)
        if (const auto keys = bindings.keys(a); !keys.empty()) caps.push_back(keyName(keys.front()));

    constexpr float kPadding = 20, kLine = 22;
    const float width = 440, height = kPadding * 2 + 22 + kLine * float(lines.size()) + (caps.empty() ? 0 : 38) + 12;
    const float x = (width_ - width) / 2, y = height_ * 0.56f;  // below the crosshair, so that the way ahead stays in view
    box(x, y, width, height, kInk, 0.86f * alpha, 12);
    box(x, y + 14, 3, height - 28, kAmber, alpha, 1.5f);
    float line = y + kPadding + 15;
    text(Font::Timer, m.hint->title, x + kPadding, line, kChalk, alpha, Align::Left, 0);
    line += 10;
    for (const std::string& l : lines) text(Font::Text, l, x + kPadding, line += kLine, kChalk, 0.92f * alpha, Align::Left, 0);
    if (!caps.empty()) {
        float left = x + kPadding;
        for (const std::string& c : caps) {
            const float w = std::max(24.0f, atlas_->measure(Font::Key, c).width / unit_ + 16);
            keyCap(c, left, line + 14, w, true, alpha);
            left += w + 6;
        }
    }
    text(Font::Label, "Return skips the hints", x + width - kPadding, y + height - 14, kChalk, 0.6f * alpha, Align::Right, 0);
}

void Hud::playback(const HudModel& m, const HudModel::Playback& p) {
    const float width = width_ * 0.62f, x = (width_ - width) / 2, y = height_ - kPlaybackBar + 44;
    const auto place = [&](double at) { return x + width * float(std::clamp(at / std::max(p.length, 1.0), 0.0, 1.0)); };
    box(x - 24, y - 44, width + 48, 92, kInk, 0.82f, 12);
    box(x, y, width, 4, kChalk, 0.25f, 2);
    box(x, y, place(p.position) - x, 4, kAmber, 1, 2);
    for (const double mark : p.marks) box(place(mark) - 1, y - 4, 2, 12, kChalk, 0.8f, 1);
    box(place(p.position) - 5, y - 3, 10, 10, kChalk, 1, 5);

    text(Font::Label, p.title, x, y - 18, kChalk, 1, Align::Left, 0);
    char speed[16];
    snprintf(speed, sizeof speed, "%g\u00D7", double(p.speed));
    text(Font::Label, std::string(p.playing ? "" : "Paused   ") + p.view + "   " + speed + "   " + formatTime(m.seconds), x + width, y - 18, kChalk, 1, Align::Right, 0);
    text(Font::Label, "Space  play or pause      \u2190 \u2192  skip      \u2191 \u2193  speed      C  camera      R  from the start      Esc or click  menu", width_ / 2, y + 31,
         kChalk, 0.7f, Align::Centre, 0);
}

bhop::Overlay Hud::build(const HudModel& m, const Settings& s, const FrameRate& rate, const Drawable& drawable) {
    const float unit = float(drawable.pixels.height) / kDesignHeight * s[Setting::HudScale];
    if (!atlas_ || unit != unit_) {
        atlas_ = std::make_unique<GlyphAtlas>(device_, unit);
        unit_ = unit;
        // Rasterise the usual characters now instead of in the middle of a run.
        std::vector<bhop::OverlayQuad> unused;
        const float white[4] = {1, 1, 1, 1};
        std::string usual;
        for (char c = ' '; c <= '~'; ++c) usual += c;
        atlas_->draw(unused, Font::Speed, "0123456789", 0, 0, white, 1);
        for (const Font f : {Font::Timer, Font::Label, Font::Text, Font::Key}) atlas_->draw(unused, f, usual + "\u00B1\u2212\u00D7\u2190\u2191\u2192\u2193", 0, 0, white, 1);
    }
    quads_.clear();
    left_ = float(drawable.picture.x);
    top_ = float(drawable.picture.y);
    width_ = float(drawable.picture.shown.width) / unit_;
    height_ = float(drawable.picture.shown.height) / unit_;
    const float safeTop = float(drawable.safeTop) / unit_;
    speedLine_ = m.playback ? height_ - kPlaybackBar - 100 : height_ * kSpeedLine;  // the keys take 82 below it

    if (m.visible) {
        const float top = safeTop + 10;
        if (s.on(Setting::HudTimer)) timer(m, top, s.on(Setting::HudCompare));
        if (s.on(Setting::HudSpeed)) speed(m);
        if (s.on(Setting::HudKeys)) keys(m, s.bindings);
        if (s.on(Setting::HudCrosshair) && m.firstPerson) crosshair(int(s[Setting::HudCrosshair]));
        if (s.on(Setting::HudStrafe) && m.jump.speed > 0)
            text(Font::Label, "Jumped at " + std::to_string(int(std::lround(m.jump.speed))) +
                                  (m.jump.rated ? "    Gain " + percent(m.jump.gain) + "    Sync " + percent(m.jump.sync) : ""),
                 width_ / 2, speedLine_ - 50, kChalk, 0.95f);
        if (s.on(Setting::HudMessages) && m.message)
            text(Font::Text, m.message->text, width_ / 2, height_ * 0.3f, kChalk, envelope(m.message->age, m.message->duration), Align::Centre, 0.75f);
        if (m.hint) hint(m, s.bindings);
        if (m.playback) playback(m, *m.playback);
    }
    if (s.on(Setting::HudFrameRate) && rate.perSecond > 0) {
        char line[48];
        snprintf(line, sizeof line, "%.0f fps    GPU %.1f ms", double(rate.perSecond), double(rate.gpuMs));
        text(Font::Label, line, 16, safeTop + 24, kChalk, 0.9f, Align::Left);
    }
    if (m.fade > 0) box(0, 0, width_ + 1, height_ + 1, {0, 0, 0}, m.fade);
    return {.quads = quads_, .atlas = atlas_->texture()};
}

}  // namespace strafe
