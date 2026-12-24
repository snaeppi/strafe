#pragma once
#include "common.h"

constant half kMinAlpha = 0.002h;

inline float distributionGgx(float nDotH, float alpha) {
    const float a2 = alpha * alpha;
    const float d = (nDotH * a2 - nDotH) * nDotH + 1;
    return a2 / (M_PI_F * d * d);
}
// Height-correlated Smith visibility, G / (4 NdotL NdotV).
inline float visibilitySmith(float nDotL, float nDotV, float alpha) {
    const float a2 = alpha * alpha;
    const float v = nDotL * sqrt(nDotV * nDotV * (1 - a2) + a2);
    const float l = nDotV * sqrt(nDotL * nDotL * (1 - a2) + a2);
    return 0.5f / max(v + l, 1e-5f);
}
inline half3 fresnelSchlick(half3 f0, half vDotH) {
    const half f = pow(1 - vDotH, 5.0h);
    return f0 + (saturate(50 * f0.g) - f0) * f;
}

// Widens a GGX lobe by the slope variance hidden inside the pixel, which removes sparkling.
inline half widenAlpha(half alpha, half variance) {
    return sqrt(saturate(alpha * alpha + min(2 * variance, 0.18h)));
}
// Screen-space variance of the interpolated normal (Tokuyoshi and Kaplanyan 2019).
inline half normalVariance(half3 n) {
    const half3 dx = dfdx(n), dy = dfdy(n);
    return 0.25h * (dot(dx, dx) + dot(dy, dy));
}
