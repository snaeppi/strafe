#include "audio/music.h"

#include "audio/sounds.h"

namespace strafe::audio {
namespace {

constexpr float kDt = 1 / kSampleRate;
constexpr int kControlInterval = 32;  // samples between filter updates
constexpr float kFadeSeconds = 7;     // chords overlap for this long

struct Chord {
    float bass;
    float notes[5];
    int next[3];
};
// Open voicings around D major. Neighbours share most of their notes, so changes are gentle.
constexpr Chord kChords[] = {
    {38, {50, 57, 62, 64, 66}, {1, 2, 3}},  // Dadd9
    {35, {47, 54, 57, 62, 66}, {2, 4, 0}},  // Bm7
    {31, {43, 55, 59, 62, 66}, {0, 3, 4}},  // Gmaj7
    {33, {45, 52, 59, 62, 64}, {0, 1, 2}},  // Asus4
    {40, {52, 55, 59, 62, 66}, {3, 2, 0}},  // Em9
};
constexpr float kScale[] = {62, 64, 66, 69, 71, 74, 76, 78, 81, 83, 86};  // D major pentatonic

// Sawtooth with its corners rounded, so that it does not alias.
float saw(float phase, float step) {
    float x = 2 * phase - 1;
    if (phase < step) {
        const float t = phase / step;
        x -= t + t - t * t - 1;
    } else if (phase > 1 - step) {
        const float t = (phase - 1) / step;
        x -= t * t + t + t + 1;
    }
    return x;
}

}  // namespace

Music::Music(uint32_t seed)
    : random_(seed), echoLeft_(size_t(0.66f * kSampleRate)), echoRight_(size_t(0.99f * kSampleRate)) {}

void Music::nextChord() {
    pad_ = 1 - pad_;
    chord_ = kChords[chord_].next[random_.below(3)];
    const Chord& chord = kChords[chord_];
    Pad& pad = pads_[size_t(pad_)];
    pad = {};
    pad.active = true;
    pad.length = random_.range(15, 22);
    for (size_t n = 0; n < kNotes; ++n)
        for (size_t o = 0; o < 3; ++o) {
            const float cents = (float(o) - 1) * random_.range(4, 7);
            pad.voices[n][o] = {random_.unit(), noteHz(chord.notes[n] + cents / 100) * kDt};
        }
    pad.bass = {0, noteHz(chord.bass) * kDt};
    untilChord_ = pad.length - kFadeSeconds;
}

void Music::nextNote() {
    if (phraseLeft_ == 0) {  // rest, then begin a new phrase
        phraseLeft_ = 2 + random_.below(5);
        untilNote_ = random_.range(4, 10);
        return;
    }
    --phraseLeft_;
    degree_ = std::clamp(degree_ + random_.below(5) - 2, 0, int(std::size(kScale)) - 1);
    Pluck& p = plucks_[pluck_];
    pluck_ = (pluck_ + 1) % plucks_.size();
    p = {.phase = 0, .step = noteHz(kScale[degree_]) * kDt, .level = random_.range(0.35f, 0.8f),
         .position = random_.range(-0.6f, 0.6f), .age = 0, .decay = random_.range(0.7f, 1.3f)};
    constexpr float kBeats[] = {0.66f, 0.99f, 1.32f, 1.98f};
    untilNote_ = kBeats[random_.below(4)] * random_.range(0.97f, 1.03f);
}

Stereo Music::playPad(Pad& pad, float energy) {
    if (!pad.active) return {};
    pad.age += kDt;
    if (pad.age >= pad.length) {
        pad.active = false;
        return {};
    }
    const float t = std::clamp(std::min(pad.age, pad.length - pad.age) / kFadeSeconds, 0.0f, 1.0f);
    const float envelope = std::sin(t * std::numbers::pi_v<float> / 2);

    Stereo sum;
    for (auto& voice : pad.voices)
        for (size_t o = 0; o < 3; ++o) {
            Oscillator& osc = voice[o];
            osc.phase += osc.step;
            osc.phase -= float(osc.phase >= 1);
            const float x = saw(osc.phase, osc.step);
            sum += Stereo{o == 2 ? x * 0.25f : x, o == 0 ? x * 0.25f : x};
        }
    if (control_ == 0) {
        pad.left.set(cutoffLeft_ * (1 + 0.5f * energy), 0.6f);
        pad.right.set(cutoffRight_ * (1 + 0.5f * energy), 0.6f);
    }
    pad.bass.phase += pad.bass.step;
    pad.bass.phase -= float(pad.bass.phase >= 1);
    // The octave above lets small speakers suggest the note they cannot play.
    const float bass = std::sin(kTau * pad.bass.phase) * 0.42f + std::sin(2 * kTau * pad.bass.phase) * 0.16f;
    return {(pad.softLeft(pad.left(sum.left * 0.11f).low) + bass * 0.5f) * envelope,
            (pad.softRight(pad.right(sum.right * 0.11f).low) + bass * 0.5f) * envelope};
}

Stereo Music::playPlucks() {
    Stereo sum;
    for (Pluck& p : plucks_) {
        if (p.level <= 0 || p.age > p.decay * 7) continue;
        p.age += kDt;
        p.phase += p.step;
        p.phase -= std::floor(p.phase);
        const float envelope = std::min(p.age / 0.006f, 1.0f) * std::exp(-p.age / p.decay);
        const float tone = std::sin(kTau * p.phase + 1.1f * std::exp(-p.age / 0.25f) * std::sin(kTau * 2 * p.phase)) +
                           0.2f * std::exp(-p.age / 0.12f) * std::sin(kTau * 4 * p.phase);
        sum += pan(tone * envelope * p.level, p.position);
    }
    return sum;
}

Stereo Music::operator()(float energy) {
    if ((untilChord_ -= kDt) <= 0) nextChord();
    if ((untilNote_ -= kDt) <= 0) nextNote();
    if (control_ == 0) {
        lfo_ += kControlInterval * kDt;
        cutoffLeft_ = 620 + 260 * std::sin(kTau * lfo_ / 23) + 90 * std::sin(kTau * lfo_ / 7.1f);
        cutoffRight_ = 620 + 260 * std::sin(kTau * lfo_ / 23 + 0.8f) + 90 * std::sin(kTau * lfo_ / 8.3f);
    }
    const Stereo pads = playPad(pads_[0], energy) + playPad(pads_[1], energy);
    control_ = (control_ + 1) % kControlInterval;

    const Stereo plucks = playPlucks();
    float& echoLeft = echoLeft_[echoLeftAt_];
    float& echoRight = echoRight_[echoRightAt_];
    const Stereo echo{echoDampLeft_(echoLeft), echoDampRight_(echoRight)};
    echoLeft = plucks.left + echo.right * 0.45f;
    echoRight = plucks.right + echo.left * 0.45f;
    echoLeftAt_ = (echoLeftAt_ + 1) % echoLeft_.size();
    echoRightAt_ = (echoRightAt_ + 1) % echoRight_.size();

    const Stereo dry = pads * 0.6f + plucks * 0.15f + echo * 0.13f;
    const Stereo wet = hall_(pads * 0.35f + plucks * 0.17f + echo * 0.15f);
    return dry + wet * 0.5f;
}

}  // namespace strafe::audio
