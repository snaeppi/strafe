#pragma once
// Conversions between the numbers a CS:S player knows and the ones the game uses.
#include <cmath>
#include <numbers>

namespace strafe {

inline constexpr float kDegreesPerCount = 0.022f;  // m_yaw and m_pitch

constexpr float degreesPerCount(float sensitivity) { return sensitivity * kDegreesPerCount; }

// Mouse travel for a full turn, the usual way to compare sensitivities between games.
constexpr float centimetresPerTurn(float sensitivity, float dpi) {
    return 360 / degreesPerCount(sensitivity) / dpi * 2.54f;
}

inline float scaleFov(float degrees, float ratio) {
    const float half = degrees * std::numbers::pi_v<float> / 360;
    return std::atan(std::tan(half) * ratio) * 360 / std::numbers::pi_v<float>;
}

// CS:S defines the field of view as the horizontal angle on a 4:3 screen. The vertical angle stays
// the same on every screen, and wider screens show more at the sides.
inline float verticalFov(float fov43) { return scaleFov(fov43, 3.0f / 4.0f); }
inline float horizontalFov(float fov43, float aspect) { return scaleFov(fov43, aspect * 3.0f / 4.0f); }

inline float wrapDegrees(float a) { return a - 360 * std::floor((a + 180) / 360); }

}  // namespace strafe
