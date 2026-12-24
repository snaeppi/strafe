#pragma once
#include <array>

#include "audio/dsp.h"

namespace strafe::audio {

// An endless, quiet piece: slow chords that melt into each other and a few plucked notes. Nothing
// repeats exactly, so there is no loop point to hear.
class Music {
public:
    explicit Music(uint32_t seed);

    // `energy` 0..1 opens the pads up a little, for example with speed.
    Stereo operator()(float energy);

private:
    static constexpr int kNotes = 5;
    struct Oscillator {
        float phase = 0, step = 0;
    };
    struct Pad {  // one chord
        std::array<std::array<Oscillator, 3>, kNotes> voices;
        Oscillator bass;
        float age = 0, length = 0;  // seconds
        Filter left{800, 0.6f}, right{800, 0.6f};
        LowPass softLeft{2500}, softRight{2500};
        bool active = false;
    };
    struct Pluck {
        float phase = 0, step = 0, level = 0, position = 0, age = 0, decay = 1;
    };

    void nextChord();
    void nextNote();
    Stereo playPad(Pad& pad, float energy);
    Stereo playPlucks();

    Random random_;
    std::array<Pad, 2> pads_;
    int pad_ = 0, chord_ = 0;
    float untilChord_ = 0;  // seconds
    std::array<Pluck, 8> plucks_;
    size_t pluck_ = 0;
    float untilNote_ = 6;
    int phraseLeft_ = 0, degree_ = 5;
    float lfo_ = 0;
    float cutoffLeft_ = 700, cutoffRight_ = 700;
    int control_ = 0;
    std::vector<float> echoLeft_, echoRight_;
    size_t echoLeftAt_ = 0, echoRightAt_ = 0;
    LowPass echoDampLeft_{2200}, echoDampRight_{2200};
    Reverb hall_{4.5f, 3200};
};

}  // namespace strafe::audio
