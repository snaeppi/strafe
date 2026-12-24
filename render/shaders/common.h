#pragma once
#include "shared.h"
using namespace metal;

constexpr sampler linearClamp(filter::linear, address::clamp_to_edge);
constexpr sampler cubeSampler(filter::linear, mip_filter::linear);

template <typename T> T square(T x) { return x * x; }
inline half luminance(half3 c) { return dot(c, half3(0.2126h, 0.7152h, 0.0722h)); }
inline float luminance(float3 c) { return dot(c, float3(0.2126f, 0.7152f, 0.0722f)); }

inline float3 decodeOctahedral(float2 e) {
    float3 n = float3(e, 1 - abs(e.x) - abs(e.y));
    const float t = saturate(-n.z);
    n.xy += select(float2(t), float2(-t), n.xy >= 0);
    return normalize(n);
}
inline float3 decodeNormal(uint packed) { return decodeOctahedral(unpack_snorm2x16_to_float(packed)); }
inline float4 decodeTangent(uint packed) {
    const float x = max(float(short(packed & 0xFFFF)) / 32767, -1.0f);
    const float y = float((packed >> 16) & 0x7FFF) / 16383.5f - 1;
    return float4(decodeOctahedral(float2(x, y)), packed >> 31 ? -1.0f : 1.0f);
}

// The tangent of a material with two layers. |w| - 1 is the share of the second.
inline float4 decodeLayeredTangent(uint packed) {
    const float2 e = float2(packed & 0xFFF, (packed >> 12) & 0x7FF) / float2(2047.5f, 1023.5f) - 1;
    return float4(decodeOctahedral(e), (packed >> 31 ? -1.0f : 1.0f) * (1 + float((packed >> 23) & 0xFF) / 255));
}
inline float3 decodeRgb9e5(uint packed) {
    return float3(packed & 0x1FF, (packed >> 9) & 0x1FF, (packed >> 18) & 0x1FF) * exp2(float(packed >> 27) - 24);
}

// Equirect convention of bmap.h: u = 0.5 looks along +x, u grows towards -y, v = 0 is up.
inline float2 skyUv(float3 direction) {
    return float2(0.5f - atan2(direction.y, direction.x) * (0.5f * M_1_PI_F),
                  acos(clamp(direction.z, -1.0f, 1.0f)) * M_1_PI_F);
}

// Direction through a texel of a cube face, `p` in [-1, 1], y down. World axes are used as is.
inline float3 cubeDirection(uint face, float2 p) {
    switch (face) {
        case 0: return float3(1, -p.y, -p.x);
        case 1: return float3(-1, -p.y, p.x);
        case 2: return float3(p.x, 1, p.y);
        case 3: return float3(p.x, -1, -p.y);
        case 4: return float3(p.x, -p.y, 1);
        default: return float3(-p.x, -p.y, -1);
    }
}

// Triangle covering the whole target.
inline float4 fullscreenPosition(uint vertexId, float depth) {
    return float4(vertexId == 1 ? 3 : -1, vertexId == 2 ? 3 : -1, depth, 1);
}

// A filter over 4 x 4 texels, made of four bilinear fetches.
struct FilterTaps {
    float2 uv[4];
    half weight[4];
};
// From the weights of the four texels along each axis, which must not be negative and add up to 1.
inline FilterTaps filterTaps(float2 base, float2 size, float2 w0, float2 w1, float2 w2, float2 w3) {
    const float2 low = w0 + w1, high = w2 + w3;
    const float2 a = (base - 0.5f + w1 / low) / size;
    const float2 b = (base + 1.5f + w3 / high) / size;
    return {{a, float2(b.x, a.y), float2(a.x, b.y), b},
            {half(low.x * low.y), half(high.x * low.y), half(low.x * high.y), half(high.x * high.y)}};
}
// Uniform cubic B-spline.
inline FilterTaps bicubicTaps(float2 uv, float2 size) {
    const float2 p = uv * size - 0.5f;
    const float2 base = floor(p);
    const float2 f = p - base;
    const float2 f2 = f * f, f3 = f2 * f;
    const float2 w0 = (1 - 3 * f + 3 * f2 - f3) / 6;
    const float2 w1 = (4 - 6 * f2 + 3 * f3) / 6;
    const float2 w3 = f3 / 6;
    return filterTaps(base, size, w0, w1, 1 - w0 - w1 - w3, w3);
}
// Bilinear interpolation blurred by 1 2 1 texels along each axis.
inline FilterTaps tentTaps(float2 uv, float2 size) {
    const float2 p = uv * size - 0.5f;
    const float2 base = floor(p);
    const float2 f = p - base;
    return filterTaps(base, size, (1 - f) / 4, (2 - f) / 4, (1 + f) / 4, f / 4);
}
