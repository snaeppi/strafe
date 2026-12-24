#include "texel_prediction.h"

#include <algorithm>

namespace bhop {
namespace {

constexpr int kMantissas = 512, kExponents = 32;

struct Texel {
    int mantissa[3], exponent;
    explicit Texel(uint32_t word) : mantissa{int(word & 511), int(word >> 9 & 511), int(word >> 18 & 511)}, exponent(int(word >> 27)) {}
    uint32_t word() const { return uint32_t(mantissa[0]) | uint32_t(mantissa[1]) << 9 | uint32_t(mantissa[2]) << 18 | uint32_t(exponent) << 27; }
    // The mantissa that says about the same with another exponent.
    int scaled(int channel, int to) const {
        const int shift = exponent - to;
        return shift > 0 ? std::min(mantissa[channel] << std::min(shift, 9), kMantissas - 1) : mantissa[channel] >> -shift;
    }
};

// The value that continues the slope between the neighbours, but no farther than the neighbours reach.
int guess(int left, int up, int corner) {
    const auto [low, high] = std::minmax(left, up);
    return corner >= high ? low : corner <= low ? high : left + up - corner;
}

struct Neighbours {
    Texel left, up, corner;
    Neighbours(const uint32_t* texels, size_t i, size_t width)
        : left(i > 0 ? texels[i - 1] : 0), up(i >= width ? texels[i - width] : left.word()), corner(i > width ? texels[i - width - 1] : up.word()) {}
    int exponent() const { return guess(left.exponent, up.exponent, corner.exponent); }
    int mantissa(int channel, int exponent) const {
        return guess(left.scaled(channel, exponent), up.scaled(channel, exponent), corner.scaled(channel, exponent));
    }
};

// Small errors of either sign become small numbers.
int folded(int error) {
    const int wrapped = (error + kMantissas + kMantissas / 2) % kMantissas - kMantissas / 2;
    return wrapped < 0 ? -2 * wrapped - 1 : 2 * wrapped;
}
int unfolded(int value) { return value & 1 ? -(value + 1) / 2 : value / 2; }

}  // namespace

void predictTexels(const uint32_t* texels, size_t count, size_t width, uint8_t* planes) {
    for (size_t i = 0; i < count; ++i) {
        const Texel texel(texels[i]);
        const Neighbours around(texels, i, width);
        int last = (texel.exponent - around.exponent()) & (kExponents - 1);
        for (int c = 0; c < 3; ++c) {
            const int error = folded(texel.mantissa[c] - around.mantissa(c, texel.exponent));
            planes[size_t(c) * count + i] = uint8_t(error);
            last |= error >> 8 << (5 + c);
        }
        planes[3 * count + i] = uint8_t(last);
    }
}

void restoreTexels(const uint8_t* planes, size_t count, size_t width, uint32_t* texels) {
    for (size_t i = 0; i < count; ++i) {
        const Neighbours around(texels, i, width);
        const int last = planes[3 * count + i];
        Texel texel(0);
        texel.exponent = (around.exponent() + last) & (kExponents - 1);
        for (int c = 0; c < 3; ++c) {
            const int error = unfolded(planes[size_t(c) * count + i] | (last >> (5 + c) & 1) << 8);
            texel.mantissa[c] = (around.mantissa(c, texel.exponent) + error) & (kMantissas - 1);
        }
        texels[i] = texel.word();
    }
}

}  // namespace bhop
