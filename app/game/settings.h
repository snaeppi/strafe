#pragma once
// Everything the player can change. One table describes each setting, and the settings screen, the
// settings file and the game all read it.
#include <array>
#include <cstdint>
#include <span>

#include "bhop/movement.h"
#include "game/display.h"
#include "game/input.h"

namespace strafe {

enum class Setting : uint8_t {
    Sensitivity, InvertPitch,
    Fullscreen, Display, AspectRatio, Scaling, Resolution, RefreshRate,
    FieldOfView, Brightness, Hdr, Bloom,
    MasterVolume, EffectsVolume, WindVolume, MusicVolume, MenuVolume,
    HudSpeed, HudTimer, HudCompare, HudKeys, HudCrosshair, HudStrafe, HudMessages, HudFrameRate,
    HudScale,
    Movement, Ghost, Hints,
    Count
};
inline constexpr size_t kSettingCount = size_t(Setting::Count);

enum class SettingPage : uint8_t { Controls, Video, Audio, Hud, Game };
// Offer is a choice among what the display has to offer, see PictureChoice. Its value is not an index.
enum class SettingKind : uint8_t { Toggle, Number, Percent, Choice, Offer };

struct SettingInfo {
    Setting setting;
    SettingPage page;
    SettingKind kind;
    const char* id;     // in the settings file
    const char* label;
    const char* help;   // one sentence, may be empty
    float min, max, step, initial;
    std::span<const char* const> choices = {};
};
std::span<const SettingInfo> settingInfos();
const SettingInfo& info(Setting setting);

struct Settings {
    Settings();

    float operator[](Setting s) const { return values[size_t(s)]; }
    bool on(Setting s) const { return values[size_t(s)] != 0; }
    void set(Setting s, float value);  // clamped to the allowed range

    // The movement preset to use on a map that asks for `mapPreset`.
    bhop::PresetId movementFor(bhop::PresetId mapPreset) const;

    PictureChoice picture() const;
    void setPicture(const PictureChoice& choice);

    std::array<float, kSettingCount> values{};
    std::string display;  // the UUID that belongs to Setting::Display, whose number means nothing
    Bindings bindings = Bindings::defaults();
    bool operator==(const Settings&) const = default;
};

const char* presetName(bhop::PresetId preset);  // shown to the player
const char* presetKey(bhop::PresetId preset);   // in file names

}  // namespace strafe
