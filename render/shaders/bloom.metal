#include "common.h"

// Progressive downsample and upsample (Jimenez 2014). Radiance above what glare should respond to is
// cut in the first step.
constant half kBrightest = 60;

inline half3 tap(texture2d<half> source, float2 uv, float2 texel, float x, float y) {
    return source.sample(linearClamp, uv + texel * float2(x, y)).rgb;
}

inline half3 downsample(texture2d<half> source, float2 uv) {
    const float2 texel = 1 / float2(source.get_width(), source.get_height());
    const half3 inner = tap(source, uv, texel, -1, -1) + tap(source, uv, texel, 1, -1) + tap(source, uv, texel, -1, 1) + tap(source, uv, texel, 1, 1);
    const half3 corners = tap(source, uv, texel, -2, -2) + tap(source, uv, texel, 2, -2) + tap(source, uv, texel, -2, 2) + tap(source, uv, texel, 2, 2);
    const half3 edges = tap(source, uv, texel, 0, -2) + tap(source, uv, texel, -2, 0) + tap(source, uv, texel, 2, 0) + tap(source, uv, texel, 0, 2);
    return inner * 0.125h + corners * 0.03125h + edges * 0.0625h + tap(source, uv, texel, 0, 0) * 0.125h;
}

kernel void bloomFirst(texture2d<half> source [[texture(0)]], texture2d<half, access::write> target [[texture(1)]],
                       constant Frame& frame [[buffer(kSlotFrame)]], ushort2 id [[thread_position_in_grid]]) {
    const float2 uv = (float2(id) + 0.5f) / float2(target.get_width(), target.get_height());
    const float2 texel = 1 / float2(source.get_width(), source.get_height());
    const half exposure = half(frame.exposure);
    half3 sum = 0;
    for (int i = 0; i < 4; ++i) {
        const half3 color = tap(source, uv, texel, i & 1 ? 0.75f : -0.75f, i & 2 ? 0.75f : -0.75f) * exposure;
        sum += color * min(1.0h, kBrightest / max3(color.r, color.g, max(color.b, 1e-3h)));
    }
    target.write(half4(sum * 0.25h, 1), id);
}

kernel void bloomDown(texture2d<half> source [[texture(0)]], texture2d<half, access::write> target [[texture(1)]],
                      ushort2 id [[thread_position_in_grid]]) {
    const float2 uv = (float2(id) + 0.5f) / float2(target.get_width(), target.get_height());
    target.write(half4(downsample(source, uv), 1), id);
}

// Adds the wider glare from the level below. `target` holds this level's own downsample.
kernel void bloomUp(texture2d<half> source [[texture(0)]], texture2d<half, access::read_write> target [[texture(1)]],
                    constant float& spread [[buffer(kSlotPass)]], ushort2 id [[thread_position_in_grid]]) {
    const float2 uv = (float2(id) + 0.5f) / float2(target.get_width(), target.get_height());
    const FilterTaps taps = tentTaps(uv, float2(source.get_width(), source.get_height()));
    half3 sum = 0;
    for (uint i = 0; i < 4; ++i) sum += taps.weight[i] * source.sample(linearClamp, taps.uv[i]).rgb;
    target.write(half4(mix(target.read(id).rgb, sum, half(spread)), 1), id);
}
