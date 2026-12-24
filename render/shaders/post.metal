#include "common.h"

struct PostVarying {
    float4 clip [[position]];
    float2 uv;
};

vertex PostVarying postVertex(uint vertexId [[vertex_id]]) {
    const float4 clip = fullscreenPosition(vertexId, 0);
    return {clip, float2(clip.x, -clip.y) * 0.5f + 0.5f};
}

constant float3x3 kP3FromRec709 = float3x3(float3(0.8224622f, 0.0331942f, 0.0170826f),
                                           float3(0.1775380f, 0.9668058f, 0.0723974f),
                                           float3(0.0000000f, 0.0000000f, 0.9105199f));

// Display brightness for scene brightness, per channel. 1 is SDR white. Values between kToe and
// kShoulder pass unchanged, darker ones gain contrast, brighter ones bend towards the headroom.
constant float kToe = 0.2f;
constant float kShoulder = 0.5f;

inline float3 toneCurve(float3 x, float peak) {
    const float3 toe = x * mix(pow(max(x, 1e-6f) / kToe, 0.3f), 1, smoothstep(0, kToe, x));
    const float range = peak - kShoulder;
    const float3 t = max(x - kShoulder, 0) / range;
    const float3 shoulder = kShoulder + range * t / powr(1 + powr(t, 1.5f), 1 / 1.5f);
    return select(shoulder, toe, x < kShoulder);
}

// White noise with a triangular distribution in [-1, 1].
inline float3 triangularNoise(uint2 pixel, uint seed) {
    uint3 v = uint3(pixel, seed) * 1664525u + 1013904223u;
    v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
    v ^= v >> 16;
    v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
    const float3 a = float3(v & 0xFFFF) / 65535, b = float3(v >> 16) / 65535;
    return a - b;
}

fragment half4 postFragment(PostVarying in [[stage_in]], constant Frame& frame [[buffer(kSlotFrame)]],
                            texture2d<half> scene [[texture(0)]], texture2d<half> bloom [[texture(1)]]) {
    const uint2 pixel = uint2(in.clip.xy);
    float3 color = float3(scene.read(pixel).rgb) * frame.exposure;
    color = mix(color, float3(bloom.sample(linearClamp, in.uv).rgb), frame.bloomStrength);

    const float2 fromCenter = (in.uv - 0.5f) * float2(frame.targetSize.x / frame.targetSize.y, 1);
    color *= 1 - 0.28f * smoothstep(0.05f, 1.1f, dot(fromCenter, fromCenter));

    color = toneCurve(max(kP3FromRec709 * color, 0), frame.headroom);
    // Half a step of a 10-bit display, scaled for its non-linear encoding.
    color += triangularNoise(pixel, frame.noise) * (sqrt(color) + 0.02f) * (1.0f / 1023);
    return half4(half3(max(color, 0)), 1);
}

// ---- A picture of another size ----

// With Catmull-Rom, which keeps edges sharp where a linear filter would blur them. It overshoots beside
// them, so the result stays between the four pixels around it. Works on square roots, which are
// closer to what the eye sees: a bright sky does not eat a thin dark line.
inline float4 cubicWeights(float t) {
    const float t2 = t * t, t3 = t2 * t;
    return float4(-t + 2 * t2 - t3, 2 - 5 * t2 + 3 * t3, t + 4 * t2 - 3 * t3, t3 - t2) * 0.5f;
}

fragment half4 placedFragment(PostVarying in [[stage_in]], texture2d<half> picture [[texture(0)]]) {
    const float2 size = float2(picture.get_width(), picture.get_height());
    const float2 at = in.uv * size - 0.5f, base = floor(at), t = at - base;
    const float2 nearest = round(at);
    if (all(abs(at - nearest) < 0.01f)) return half4(picture.read(uint2(nearest)).rgb, 1);  // always if only the bars differ
    const float4 wx = cubicWeights(t.x), wy = cubicWeights(t.y);
    const int2 last = int2(size) - 1;
    half3 sum = 0, low = HALF_MAX, high = 0;
    for (int y = 0; y < 4; ++y)
        for (int x = 0; x < 4; ++x) {
            const half3 c = sqrt(picture.read(uint2(clamp(int2(base) + int2(x, y) - 1, 0, last))).rgb);
            sum += c * half(wx[x] * wy[y]);
            const bool inner = (x == 1 || x == 2) && (y == 1 || y == 2);
            if (inner) low = min(low, c), high = max(high, c);
        }
    sum = clamp(sum, low, high);
    return half4(sum * sum, 1);
}

// ---- Overlay ----

struct OverlayQuad {
    float4 rect, uv, color;
    float cornerRadius;
    uint textured;
    uint2 reserved;
};
struct OverlayVarying {
    float4 clip [[position]];
    float2 uv;
    float2 fromCenter;  // pixels
    float2 halfSize [[flat]];
    half4 color [[flat]];
    float cornerRadius [[flat]];
    uint textured [[flat]];
};

vertex OverlayVarying overlayVertex(uint vertexId [[vertex_id]], uint quadId [[instance_id]],
                                    constant Frame& frame [[buffer(kSlotFrame)]],
                                    const device OverlayQuad* quads [[buffer(kSlotPass)]]) {
    const device OverlayQuad& quad = quads[quadId];
    const float2 corner = float2(vertexId & 1, vertexId >> 1);
    const float2 halfSize = quad.rect.zw * 0.5f;
    // One extra pixel around shapes leaves room for the anti-aliased edge.
    const float2 fromCenter = (corner * 2 - 1) * (halfSize + (quad.textured ? 0 : 1));
    const float2 pixel = quad.rect.xy + halfSize + fromCenter;
    OverlayVarying out;
    out.clip = float4(pixel.x / frame.overlaySize.x * 2 - 1, 1 - pixel.y / frame.overlaySize.y * 2, 0, 1);
    out.uv = mix(quad.uv.xy, quad.uv.zw, corner);
    out.fromCenter = fromCenter;
    out.halfSize = halfSize;
    out.color = half4(quad.color);
    out.cornerRadius = min(quad.cornerRadius, min(halfSize.x, halfSize.y));
    out.textured = quad.textured;
    return out;
}

fragment half4 overlayFragment(OverlayVarying in [[stage_in]], texture2d<half> atlas [[texture(0)]]) {
    if (in.textured) return in.color * atlas.sample(linearClamp, in.uv).r;
    const float2 q = abs(in.fromCenter) - in.halfSize + in.cornerRadius;
    const float outside = length(max(q, 0)) + min(max(q.x, q.y), 0.0f) - in.cornerRadius;
    return in.color * half(saturate(0.5f - outside));
}
