#pragma once
#include <memory>

#include "bhop/renderer.h"
#include "game/hud_model.h"
#include "game/settings.h"
#include "shell/glyphs.h"

namespace strafe {

struct FrameRate {
    float perSecond = 0;
    float gpuMs = 0;
};

// Lays out the heads-up display on the picture. Distances are in points. At the normal HUD size 982
// of them span the display's height, as on the built-in one, whatever the size of the picture.
class Hud {
public:
    explicit Hud(id<MTLDevice> device) : device_(device) {}

    // The result is valid until the next call.
    bhop::Overlay build(const HudModel& model, const Settings& settings, const FrameRate& rate, const Drawable& drawable);

private:
    enum class Align { Left, Centre, Right };
    struct Color {
        float r, g, b;
    };
    float text(Font font, const std::string& s, float x, float y, Color color, float alpha, Align align = Align::Centre, float halo = 0.85f);
    void box(float x, float y, float width, float height, Color color, float alpha, float radius = 0);
    void keyCap(const std::string& name, float x, float y, float width, bool down, float alpha);

    void speed(const HudModel& m);
    void timer(const HudModel& m, float top, bool compare);
    void keys(const HudModel& m, const Bindings& bindings);
    void crosshair(int style);
    void hint(const HudModel& m, const Bindings& bindings);
    void playback(const HudModel& m, const HudModel::Playback& p);
    static const Color kChalk, kInk, kAmber, kAhead, kBehind;

    id<MTLDevice> device_;
    std::unique_ptr<GlyphAtlas> atlas_;
    std::vector<bhop::OverlayQuad> quads_;
    float unit_ = 2;  // pixels per point
    float left_ = 0, top_ = 0;      // corner of the picture, pixels
    float width_ = 0, height_ = 0;  // of the picture, points
    float speedLine_ = 0;
};

}  // namespace strafe
