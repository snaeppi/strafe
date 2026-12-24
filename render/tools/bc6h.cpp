#include "bc6h.h"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <limits>

namespace bhop {
namespace {

// Everything here happens on the bit patterns of half floats, which are close to a logarithm. Equal
// steps are about equally visible at any brightness, and the format interpolates there as well.
using Color = simd_float3;

constexpr int kWeights[16] = {0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64};
constexpr float kLargest = 0x7BFF;  // the bits of 65504
constexpr float kChannel[3] = {1, 1.5f, 0.6f};  // how much an error in it counts

// The modes with one line of colours per block. The more bits the start of the line has, the closer
// its end must be.
struct Mode {
    uint32_t code;
    int bits;       // of the start
    int deltaBits;  // of the way to the end, 0 if the end is stored on its own
};
constexpr Mode kModes[] = {{0b01111, 16, 4}, {0b01011, 12, 8}, {0b00111, 11, 9}, {0b00011, 10, 0}};

struct Line {
    int from[3], to[3];  // quantised to Mode::bits
};

int unquantize(int value, int bits) {
    if (bits == 16 || value == 0) return value;
    if (value == (1 << bits) - 1) return 0xFFFF;
    return ((value << 16) + 0x8000) >> bits;
}

struct Block {
    float channel[3][16];

    // The colours the hardware makes from a line, one vector per channel.
    static void palette(const Line& line, int bits, simd_float16 (&out)[3]) {
        for (int c = 0; c < 3; ++c) {
            const int a = unquantize(line.from[c], bits), b = unquantize(line.to[c], bits);
            for (int i = 0; i < 16; ++i) out[c][i] = float(((a * (64 - kWeights[i]) + b * kWeights[i] + 32) >> 6) * 31 >> 6);
        }
    }
    simd_float16 distances(const simd_float16 (&colors)[3], int texel) const {
        simd_float16 sum = 0;
        for (int c = 0; c < 3; ++c) {
            const simd_float16 difference = colors[c] - channel[c][texel];
            sum += difference * difference * kChannel[c];
        }
        return sum;
    }
    float error(const Line& line, int bits, float limit) const {
        simd_float16 colors[3];
        palette(line, bits, colors);
        float sum = 0;
        for (int i = 0; i < 16 && sum < limit; ++i) sum += simd_reduce_min(distances(colors, i));
        return sum;
    }
    void indices(const Line& line, int bits, int (&out)[16]) const {
        simd_float16 colors[3];
        palette(line, bits, colors);
        for (int i = 0; i < 16; ++i) {
            const simd_float16 distance = distances(colors, i);
            int best = 0;
            for (int k = 1; k < 16; ++k) if (distance[k] < distance[best]) best = k;
            out[i] = best;
        }
    }
    Color at(int i) const { return {channel[0][i], channel[1][i], channel[2][i]}; }
};

struct Segment {
    Color from, to;
};

// The line that leaves the smallest squares, before any rounding.
Segment fitSegment(const Block& block) {
    Color mean = 0;
    for (int i = 0; i < 16; ++i) mean += block.at(i) / 16;
    simd_float3x3 covariance{};
    for (int i = 0; i < 16; ++i) {
        const Color d = block.at(i) - mean;
        for (int c = 0; c < 3; ++c) covariance.columns[c] += d * d[c];
    }
    Color axis = {1, 1, 1};
    for (int i = 0; i < 8; ++i) {
        const Color next = simd_mul(covariance, axis);
        const float length = simd_length(next);
        if (length < 1e-6f) return {mean, mean};
        axis = next / length;
    }
    float low = 0, high = 0;
    for (int i = 0; i < 16; ++i) {
        const float t = simd_dot(block.at(i) - mean, axis);
        low = std::min(low, t);
        high = std::max(high, t);
    }
    Segment segment = {mean + axis * low, mean + axis * high};
    for (int round = 0; round < 3; ++round) {
        const Color way = segment.to - segment.from;
        const float squared = simd_length_squared(way);
        if (squared < 1e-6f) break;
        float aa = 0, ab = 0, bb = 0;
        Color ax = 0, bx = 0;
        for (int i = 0; i < 16; ++i) {
            const float t = std::round(std::clamp(simd_dot(block.at(i) - segment.from, way) / squared, 0.0f, 1.0f) * 15) / 15;
            aa += (1 - t) * (1 - t), ab += t * (1 - t), bb += t * t;
            ax += block.at(i) * (1 - t), bx += block.at(i) * t;
        }
        const float determinant = aa * bb - ab * ab;
        if (determinant < 1e-3f) break;
        segment = {(ax * bb - bx * ab) / determinant, (bx * aa - ax * ab) / determinant};
    }
    return segment;
}

bool fits(const Line& line, const Mode& mode) {
    const int reach = mode.deltaBits ? (1 << (mode.deltaBits - 1)) - 1 : 1 << mode.bits;
    for (int c = 0; c < 3; ++c) if (std::abs(line.to[c] - line.from[c]) > reach) return false;
    return true;
}

Line quantize(const Segment& segment, const Mode& mode) {
    Line line;
    const int largest = (1 << mode.bits) - 1;
    const int reach = mode.deltaBits ? (1 << (mode.deltaBits - 1)) - 1 : largest;
    for (int c = 0; c < 3; ++c) {
        const auto nearest = [&](float value) {
            return std::clamp(int(std::clamp(value, 0.0f, kLargest) * (64.0f / 31) / float(1 << (16 - mode.bits))), 0, largest);
        };
        line.from[c] = nearest(segment.from[c]);
        line.to[c] = std::clamp(nearest(segment.to[c]), line.from[c] - reach, line.from[c] + reach);
    }
    return line;
}

// Moves the ends step by step as long as that helps. Returns the error.
float refine(const Block& block, const Mode& mode, Line& line, float target) {
    float best = block.error(line, mode.bits, std::numeric_limits<float>::infinity());
    const int largest = (1 << mode.bits) - 1;
    for (int round = 0; round < 12; ++round) {
        bool better = false;
        for (int move = 0; move < 18; ++move) {
            const int channel = move % 3, which = move / 3 % 3;  // one end, the other, or both
            const int step = move < 9 ? 1 : -1;
            Line next = line;
            if (which != 1) next.from[channel] += step;
            if (which != 0) next.to[channel] += step;
            if (std::min(next.from[channel], next.to[channel]) < 0 || std::max(next.from[channel], next.to[channel]) > largest || !fits(next, mode)) continue;
            const float error = block.error(next, mode.bits, best);
            if (error >= best) continue;
            best = error;
            line = next;
            better = true;
        }
        if (!better || best <= target) break;
    }
    return best;
}

class BitWriter {
public:
    explicit BitWriter(uint8_t (&out)[16]) : out_(out) { std::memset(out, 0, 16); }
    void put(uint32_t value, int count) {
        for (int i = 0; i < count; ++i, ++position_) out_[position_ / 8] |= uint8_t((value >> i & 1) << (position_ % 8));
    }

private:
    uint8_t (&out_)[16];
    int position_ = 0;
};

void write(const Mode& mode, Line line, int (&indices)[16], uint8_t (&out)[16]) {
    // The top bit of the first index is not stored and counts as 0.
    if (indices[0] >= 8) {
        std::swap(line.from, line.to);
        for (int& index : indices) index = 15 - index;
    }
    BitWriter bits(out);
    bits.put(mode.code, 5);
    for (const int from : line.from) bits.put(uint32_t(from), 10);
    for (int c = 0; c < 3; ++c) {
        if (!mode.deltaBits) {
            bits.put(uint32_t(line.to[c]), 10);
            continue;
        }
        bits.put(uint32_t(line.to[c] - line.from[c]), mode.deltaBits);
        for (int bit = mode.bits - 1; bit >= 10; --bit) bits.put(uint32_t(line.from[c]) >> bit, 1);
    }
    for (int i = 0; i < 16; ++i) bits.put(uint32_t(indices[i]), i == 0 ? 3 : 4);
}

}  // namespace

void encodeBc6h(const simd_half4 (&texels)[16], uint8_t (&out)[16]) {
    Block block;
    for (int i = 0; i < 16; ++i) {
        for (int c = 0; c < 3; ++c) {
            uint16_t bits;
            const __fp16 value = texels[i][c];
            std::memcpy(&bits, &value, 2);
            block.channel[c][i] = bits > 0x7C00 ? 0 : std::min(float(bits), kLargest);
        }
    }
    const Segment segment = fitSegment(block);
    const Mode* mode = nullptr;
    Line line{};
    float error = std::numeric_limits<float>::infinity();
    for (const Mode& candidate : kModes) {
        Line own = quantize(segment, candidate);
        const float reached = refine(block, candidate, own, 0);
        if (reached >= error) continue;
        error = reached;
        line = own;
        mode = &candidate;
    }
    int indices[16];
    block.indices(line, mode->bits, indices);
    write(*mode, line, indices, out);
}

}  // namespace bhop
