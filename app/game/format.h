#pragma once
#include <cmath>
#include <cstdio>
#include <string>

namespace strafe {

// 7.25, 1:07.25, 1:02:07.25. Cut, not rounded, like a stopwatch.
inline std::string formatTime(double seconds, int decimals = 2) {
    const double scale = std::pow(10.0, decimals);
    // Ticks times tick length, as floats, can be a ten-millionth too small, which would cut 16.030 to 16.029.
    const auto units = static_cast<long long>(std::max(0.0, seconds) * (1 + 2e-7) * scale);
    const long long whole = units / static_cast<long long>(scale), hours = whole / 3600, minutes = whole / 60 % 60;
    const int rest = int(units % static_cast<long long>(scale)), secs = int(whole % 60);
    char text[48];
    if (hours) snprintf(text, sizeof text, "%lld:%02lld:%02d.%0*d", hours, minutes, secs, decimals, rest);
    else if (minutes) snprintf(text, sizeof text, "%lld:%02d.%0*d", minutes, secs, decimals, rest);
    else snprintf(text, sizeof text, "%d.%0*d", secs, decimals, rest);
    return text;
}

// +0.31 or -1.20, with a real minus sign. Equal is ±0.00.
inline std::string formatDifference(double seconds, int decimals = 2) {
    return (std::abs(seconds) < 1e-6 ? "\u00B1" : seconds < 0 ? "\u2212" : "+") + formatTime(std::abs(seconds), decimals);
}

}  // namespace strafe
