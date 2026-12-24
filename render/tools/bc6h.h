#pragma once
// Block compression for HDR colour: BC6H unsigned, 16 bytes per 4 x 4 texels.
#include <cstdint>

#include <simd/simd.h>

namespace bhop {

// Row by row. Negative values become 0. Alpha is ignored.
void encodeBc6h(const simd_half4 (&texels)[16], uint8_t (&block)[16]);

}  // namespace bhop
