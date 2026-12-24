#include "common.h"

// Adds up log2 of the scene's luminance over a grid of points. The centre of the view counts most.
constant int kGrid = 64;
constant int kGroup = 16;

kernel void meterScene(texture2d<half> scene [[texture(0)]], device atomic_float* sums [[buffer(kSlotPass)]],
                       ushort2 id [[thread_position_in_grid]]) {
    constexpr int perThread = kGrid / kGroup;
    float weighted = 0, total = 0;
    for (int i = 0; i < perThread * perThread; ++i) {
        const float2 uv = (float2(id) * perThread + float2(i % perThread, i / perThread) + 0.5f) / kGrid;
        const float weight = exp(-3 * length_squared(uv - 0.5f));
        weighted += weight * log2(clamp(luminance(float3(scene.sample(linearClamp, uv, level(0)).rgb)), 1e-4f, 1e4f));
        total += weight;
    }
    // One addition per SIMD group keeps the threads from queueing up at the atomics.
    weighted = simd_sum(weighted);
    total = simd_sum(total);
    if (simd_is_first()) {
        atomic_fetch_add_explicit(&sums[0], weighted, memory_order_relaxed);
        atomic_fetch_add_explicit(&sums[1], total, memory_order_relaxed);
    }
}
