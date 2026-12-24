#include "bc5.h"

#include <algorithm>
#include <cmath>
#include <cstring>

namespace bhop {
namespace {

// A channel of a block is a line of eight values from `from` to `to`, and which of them each texel takes.
struct Line {
    int from, to;
};

int nearestStep(float value, Line line) {
    if (line.to == line.from) return 0;
    return int(std::lround(std::clamp((value - float(line.from)) / float(line.to - line.from), 0.0f, 1.0f) * 7));
}

float error(const float (&values)[16], Line line) {
    float sum = 0;
    for (const float value : values) {
        const float difference = float(line.from) + float(line.to - line.from) * float(nearestStep(value, line)) / 7 - value;
        sum += difference * difference;
    }
    return sum;
}

// The ends that leave the smallest squares when every texel keeps its step.
Line refit(const float (&values)[16], Line line) {
    float aa = 0, ab = 0, bb = 0, ax = 0, bx = 0;
    for (const float value : values) {
        const float t = float(nearestStep(value, line)) / 7;
        aa += (1 - t) * (1 - t), ab += t * (1 - t), bb += t * t, ax += value * (1 - t), bx += value * t;
    }
    const float determinant = aa * bb - ab * ab;
    if (determinant < 1e-4f) return line;
    const auto end = [](float value) { return std::clamp(int(std::lround(value)), 0, 255); };
    return {end((ax * bb - bx * ab) / determinant), end((bx * aa - ax * ab) / determinant)};
}

Line fitLine(const float (&values)[16]) {
    const auto [low, high] = std::minmax_element(std::begin(values), std::end(values));
    Line line = {int(*low), int(*high)};
    float best = error(values, line);
    const auto accept = [&](Line next) {
        if (next.from < 0 || next.to > 255 || next.from > next.to) return false;
        const float reached = error(values, next);
        if (reached >= best) return false;
        best = reached;
        line = next;
        return true;
    };
    while (accept(refit(values, line))) {}
    for (bool better = true; better;) {
        better = false;
        for (const Line step : {Line{-1, 0}, {1, 0}, {0, -1}, {0, 1}, {-1, 1}, {1, -1}, {1, 1}, {-1, -1}}) better |= accept({line.from + step.from, line.to + step.to});
    }
    return line;
}

void encodeChannel(const float (&values)[16], uint8_t* out) {
    const Line line = fitLine(values);
    // The larger end comes first, which selects eight values rather than six. Its code is 0, that of
    // the other end 1, and those between follow from the larger to the smaller.
    uint64_t bits = uint64_t(line.to) | uint64_t(line.from) << 8;
    for (int i = 0; i < 16; ++i) {
        const int down = 7 - nearestStep(values[i], line);
        const int code = line.from == line.to || down == 0 ? 0 : down == 7 ? 1 : down + 1;
        bits |= uint64_t(code) << (16 + 3 * i);
    }
    std::memcpy(out, &bits, 8);
}

}  // namespace

void encodeBc5(const uint8_t (&texels)[16][4], uint8_t (&block)[16]) {
    for (int channel = 0; channel < 2; ++channel) {
        float values[16];
        for (int i = 0; i < 16; ++i) values[i] = texels[i][channel];
        encodeChannel(values, block + 8 * channel);
    }
}

}  // namespace bhop
