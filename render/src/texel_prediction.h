#pragma once
// A light map changes little from texel to texel, but its words hide that from general compressors.
// This stores each texel as what a guess from its neighbours got wrong. bmap.h describes the result.
#include <cstddef>
#include <cstdint>

namespace bhop {

// `planes` receives four bytes per texel. `width` is the length of a row in texels.
void predictTexels(const uint32_t* texels, size_t count, size_t width, uint8_t* planes);
void restoreTexels(const uint8_t* planes, size_t count, size_t width, uint32_t* texels);

}  // namespace bhop
