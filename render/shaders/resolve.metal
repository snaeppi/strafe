#include "common.h"

struct MainAttachments {
    half4 color [[color(0)]];
};

// Averages the samples of a pixel by how bright they end up on screen rather than by raw radiance,
// so that an edge against a bright light is as smooth as any other. Runs in tile memory.
kernel void resolveTile(imageblock<MainAttachments, imageblock_layout_implicit> block,
                        ushort2 pixel [[thread_position_in_threadgroup]],
                        constant Frame& frame [[buffer(kSlotFrame)]]) {
    const ushort colorCount = block.get_num_colors(pixel);
    half3 sum = 0;
    half weightSum = 0;
    for (ushort i = 0; i < colorCount; ++i) {
        const half3 color = clamp(block.read(pixel, i, imageblock_data_rate::color).color.rgb, 0, 30000);
        const half weight = half(popcount(block.get_color_coverage_mask(pixel, i))) / (1 + max3(color.r, color.g, color.b) * half(frame.exposure));
        sum += color * weight;
        weightSum += weight;
    }
    block.write({half4(sum / weightSum, 1)}, pixel, ushort(0xF));
}
