#pragma once
// Block compression for two channels: BC5 unsigned, 16 bytes per 4 x 4 texels.
#include <cstdint>

namespace bhop {

// Reads red and green of 16 texels of four bytes, row by row.
void encodeBc5(const uint8_t (&texels)[16][4], uint8_t (&block)[16]);

}  // namespace bhop
