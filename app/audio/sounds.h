#pragma once
// Short sounds, synthesised once at startup.
#include <array>
#include <vector>

#include "audio/dsp.h"
#include "bhop/bmap.h"

namespace strafe::audio {

using Sample = std::vector<Stereo>;

inline constexpr int kSurfaces = 4;    // bhop::bmap::SurfaceKind
inline constexpr int kVariations = 6;  // of each sound that repeats a lot

struct SoundBank {
    std::array<std::array<Sample, kVariations>, kSurfaces> step;
    std::array<std::array<Sample, kVariations>, kSurfaces> land;
    std::array<Sample, kVariations> jump;
    Sample thump;  // weight under a hard landing
    Sample start, checkpoint, checkpointAhead, checkpointBehind, finish, personalBest, reset, save;
    Sample menuMove, menuSelect, menuBack, menuAdjust;
};
SoundBank makeSounds();

float noteHz(float midi);
// One struck note of a soft bell, added to `out` starting at `at` seconds.
void addBell(Sample& out, float at, float midi, float level, float decay, float position);

}  // namespace strafe::audio
