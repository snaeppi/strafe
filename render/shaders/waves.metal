#include "common.h"

// Open-water waves as a sum of sinusoids that repeat over the tile. Writes the slope, its square so
// that mipmaps hold the slope variance, and its divergence, which focuses light into caustics.
constant int kWaveCount = 48;

inline float hash(uint n) {
    n = (n ^ 61) ^ (n >> 16);
    n *= 9; n ^= n >> 4; n *= 0x27d4eb2d; n ^= n >> 15;
    return float(n) / float(0xFFFFFFFFu);
}

kernel void simulateWaves(texture2d<half, access::write> target [[texture(0)]],
                          constant Frame& frame [[buffer(kSlotFrame)]], ushort2 id [[thread_position_in_grid]]) {
    const float2 p = (float2(id) + 0.5f) / float2(target.get_width(), target.get_height()) * 2 * M_PI_F;
    float2 slope = 0;
    float divergence = 0;
    for (int i = 0; i < kWaveCount; ++i) {
        const float cycles = exp2(mix(0.8f, 5.3f, (i + hash(i * 4)) / kWaveCount));
        const float angle = 0.6f + 2.4f * (hash(i * 4 + 1) - 0.5f) * (0.4f + 0.6f * i / kWaveCount);
        const float2 k = round(cycles * float2(cos(angle), sin(angle)));
        const float magnitude = max(length(k), 1.0f);
        // Deep water: short waves travel slower, frequency grows with the root of the wave number.
        const float phase = dot(k, p) - fmod(sqrt(magnitude) * 0.85f * frame.time, 2 * M_PI_F) + 2 * M_PI_F * hash(i * 4 + 2);
        const float steepness = 0.03f * pow(magnitude, -0.12f);
        slope += k / magnitude * steepness * cos(phase);
        divergence -= magnitude * steepness * sin(phase);
    }
    target.write(half4(half2(slope), half(dot(slope, slope)), half(divergence)), id);
}
