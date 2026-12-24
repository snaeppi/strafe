#include "game/settings.h"

#include <algorithm>
#include <cmath>

namespace strafe {
namespace {

constexpr const char* kMovementChoices[] = {"Map default", "Stock CS:S", "Bhop", "Surf"};
constexpr const char* kCrosshairChoices[] = {"Off", "Cross", "Dot"};
constexpr const char* kAspectChoices[] = {"Display", "16:10", "16:9", "4:3"};  // as in Aspect
constexpr const char* kScalingChoices[] = {"Black bars", "Stretched"};

using enum SettingPage;
using enum SettingKind;
constexpr SettingInfo kInfos[] = {
    {Setting::Sensitivity, Controls, Number, "sensitivity", "Sensitivity",
     "The same number as in CS:S. One mouse count turns 0.022 degrees times this.", 0.01f, 30, 0.05f, 2},
    {Setting::InvertPitch, Controls, Toggle, "invert_pitch", "Invert vertical look", "", 0, 1, 1, 0},

    {Setting::Fullscreen, Video, Toggle, "fullscreen", "Full screen",
     "Covers the whole display, including the strip beside the notch.", 0, 1, 1, 1},
    {Setting::Display, Video, Offer, "display", "Display", "Automatic is the one the game was opened on.", 0, 0, 1, 0},
    {Setting::AspectRatio, Video, Choice, "aspect_ratio", "Aspect ratio", "A narrower picture shows less at the sides.", 0, 3, 1, 0,
     kAspectChoices},
    {Setting::Scaling, Video, Choice, "scaling", "Scaling",
     "Black bars keep the shape. Stretched fills the display and makes everything look wider.", 0, 1, 1, 0, kScalingChoices},
    {Setting::Resolution, Video, Offer, "resolution", "Resolution",
     "The size the game is drawn at. Menus and the HUD stay sharp and keep their size.", 0, 16384, 1, 0},
    {Setting::RefreshRate, Video, Offer, "refresh_rate", "Refresh rate", "A lower rate saves power.", 0, 1000, 1, 0},
    {Setting::FieldOfView, Video, Number, "field_of_view", "Field of view",
     "Measured as in CS:S, across a 4:3 screen. Wider screens see more at the sides.", 70, 120, 1, 90},
    {Setting::Brightness, Video, Number, "brightness", "Brightness", "Exposure in stops.", -2, 2, 0.1f, 0},
    {Setting::Hdr, Video, Toggle, "hdr", "HDR highlights",
     "Lets the sun and lamps go brighter than white on displays that can show it.", 0, 1, 1, 1},
    {Setting::Bloom, Video, Toggle, "bloom", "Bloom", "A soft glow around very bright areas.", 0, 1, 1, 1},

    {Setting::MasterVolume, Audio, Percent, "master_volume", "Master", "", 0, 1, 0.05f, 0.8f},
    {Setting::EffectsVolume, Audio, Percent, "effects_volume", "Steps, jumps and surfing", "", 0, 1, 0.05f, 0.8f},
    {Setting::WindVolume, Audio, Percent, "wind_volume", "Wind", "", 0, 1, 0.05f, 0.7f},
    {Setting::MusicVolume, Audio, Percent, "music_volume", "Music", "", 0, 1, 0.05f, 0.45f},
    {Setting::MenuVolume, Audio, Percent, "menu_volume", "Menus and timer", "", 0, 1, 0.05f, 0.7f},

    {Setting::HudSpeed, Hud, Toggle, "hud_speed", "Speed", "", 0, 1, 1, 1},
    {Setting::HudTimer, Hud, Toggle, "hud_timer", "Timer and stage", "", 0, 1, 1, 1},
    {Setting::HudCompare, Hud, Toggle, "hud_compare", "Difference to personal best",
     "Shown for a moment at every checkpoint.", 0, 1, 1, 1},
    {Setting::HudKeys, Hud, Toggle, "hud_keys", "Pressed keys", "", 0, 1, 1, 1},
    {Setting::HudCrosshair, Hud, Choice, "hud_crosshair", "Crosshair", "", 0, 2, 1, 1, kCrosshairChoices},
    {Setting::HudStrafe, Hud, Toggle, "hud_strafe", "Gain and sync",
     "After each jump, how much of the possible speed you gained and how often key and turn agreed.", 0, 1, 1, 0},
    {Setting::HudMessages, Hud, Toggle, "hud_messages", "Messages", "", 0, 1, 1, 1},
    {Setting::HudFrameRate, Hud, Toggle, "hud_frame_rate", "Frame rate", "", 0, 1, 1, 0},
    {Setting::HudScale, Hud, Percent, "hud_scale", "Size", "", 0.6f, 1.6f, 0.05f, 1},

    {Setting::Movement, Game, Choice, "movement", "Movement",
     "Personal bests are kept separately for each kind of movement.", 0, 3, 1, 0, kMovementChoices},
    {Setting::Ghost, Game, Toggle, "ghost", "Race your personal best",
     "Shows a translucent figure running your best run next to you.", 0, 1, 1, 1},
    {Setting::Hints, Game, Toggle, "hints", "Hints in the training map", "", 0, 1, 1, 1},
};
static_assert(std::size(kInfos) == kSettingCount);

}  // namespace

std::span<const SettingInfo> settingInfos() { return kInfos; }
const SettingInfo& info(Setting setting) { return kInfos[size_t(setting)]; }

Settings::Settings() {
    for (const SettingInfo& i : kInfos) values[size_t(i.setting)] = i.initial;
}

void Settings::set(Setting s, float value) {
    const SettingInfo& i = info(s);
    if (!std::isfinite(value)) return;
    if (i.kind == Toggle || i.kind == Choice) value = std::round(value);
    values[size_t(s)] = std::clamp(value, i.min, i.max);
}

PictureChoice Settings::picture() const {
    return {.display = display, .aspect = Aspect(int((*this)[Setting::AspectRatio])), .height = (*this)[Setting::Resolution],
            .stretched = on(Setting::Scaling), .rate = (*this)[Setting::RefreshRate]};
}

void Settings::setPicture(const PictureChoice& c) {
    display = c.display;
    set(Setting::AspectRatio, float(c.aspect));
    set(Setting::Resolution, c.height);
    set(Setting::Scaling, c.stretched);
    set(Setting::RefreshRate, c.rate);
}

bhop::PresetId Settings::movementFor(bhop::PresetId mapPreset) const {
    const int choice = int((*this)[Setting::Movement]);
    return choice == 0 ? mapPreset : bhop::PresetId(choice - 1);
}

const char* presetName(bhop::PresetId preset) {
    switch (preset) {
        case bhop::PresetId::Stock: return "Stock CS:S";
        case bhop::PresetId::Bhop: return "Bhop";
        case bhop::PresetId::Surf: return "Surf";
    }
    return "Unknown";
}

const char* presetKey(bhop::PresetId preset) {
    switch (preset) {
        case bhop::PresetId::Stock: return "stock";
        case bhop::PresetId::Bhop: return "bhop";
        case bhop::PresetId::Surf: return "surf";
    }
    return "unknown";
}

}  // namespace strafe
