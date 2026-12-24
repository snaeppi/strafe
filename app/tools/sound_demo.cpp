// Writes a WAV tour of every sound, for listening and for looking at spectrograms.
//
//     sound_demo <output.wav>
#include <cstdio>
#include <vector>

#include "audio/mixer.h"

using namespace strafe::audio;

namespace {

class Tape {
public:
    void wait(float seconds) {
        for (int left = int(seconds * kSampleRate / 256); left > 0; --left) {
            float l[256], r[256];
            mixer.render(l, r, 256);
            for (int i = 0; i < 256; ++i)
                for (const float x : {l[i], r[i]}) samples_.push_back(int16_t(std::lround(x * 32767)));
        }
    }
    void mark(const char* what) const { printf("%7.2f  %s\n", double(samples_.size()) / 2 / kSampleRate, what); }
    bool save(const char* path) const {
        FILE* f = fopen(path, "wb");
        if (!f) return false;
        const uint32_t bytes = uint32_t(samples_.size() * 2), rate = uint32_t(kSampleRate), format = 16, perSecond = rate * 4, total = bytes + 36;
        const uint16_t kind[] = {1, 2}, frame[] = {4, 16};
        fwrite("RIFF", 1, 4, f), fwrite(&total, 4, 1, f), fwrite("WAVEfmt ", 1, 8, f), fwrite(&format, 4, 1, f);
        fwrite(kind, 2, 2, f), fwrite(&rate, 4, 1, f), fwrite(&perSecond, 4, 1, f), fwrite(frame, 2, 2, f);
        fwrite("data", 1, 4, f), fwrite(&bytes, 4, 1, f), fwrite(samples_.data(), 2, samples_.size(), f);
        return fclose(f) == 0;
    }
    Mixer mixer{5};

private:
    std::vector<int16_t> samples_;
};

}  // namespace

int main(int argc, char** argv) {
    if (argc != 2) return fprintf(stderr, "usage: sound_demo <output.wav>\n"), 1;
    using enum bhop::bmap::SurfaceKind;
    constexpr const char* kNames[] = {"stone", "metal", "glass", "wood"};
    Tape tape;
    Mixer& m = tape.mixer;
    m.setVolumes({1, 1, 1, 0, 1});
    m.setScene({.speed = 250, .surf = 0, .surfTilt = 0, .surface = Stone, .audible = true});
    tape.wait(0.5f);
    for (int s = 0; s < kSurfaces; ++s) {
        tape.mark((std::string("steps, jump, landings on ") + kNames[s]).c_str());
        const auto kind = bhop::bmap::SurfaceKind(s);
        for (int i = 0; i < 6; ++i) m.play(Cue::Step, 1, kind), tape.wait(0.33f);
        m.play(Cue::Jump, 1, kind), tape.wait(0.72f);
        for (const float speed : {300.0f, 600.0f, 1100.0f}) m.play(Cue::Land, speed, kind), tape.wait(0.8f);
    }
    tape.mark("wind from 250 to 3000 and back");
    for (int i = 0; i <= 100; ++i) m.setScene({.speed = 250 + 27.5f * float(i), .surf = 0, .surfTilt = 0, .surface = Stone, .audible = true}), tape.wait(0.05f);
    for (int i = 100; i >= 0; --i) m.setScene({.speed = 250 + 27.5f * float(i), .surf = 0, .surfTilt = 0, .surface = Stone, .audible = true}), tape.wait(0.03f);
    for (int s = 0; s < kSurfaces; ++s) {
        tape.mark((std::string("surfing on ") + kNames[s]).c_str());
        for (const float on : {1.0f, 0.0f, 1.0f, 0.0f})
            m.setScene({.speed = 1500, .surf = on, .surfTilt = on > 0 ? 0.9f : 0, .surface = bhop::bmap::SurfaceKind(s), .audible = true}), tape.wait(on > 0 ? 1.5f : 0.5f);
    }
    m.setScene({});
    tape.wait(1.5f);
    const std::pair<Cue, const char*> cues[] = {
        {Cue::Start, "start"}, {Cue::Checkpoint, "checkpoint"}, {Cue::CheckpointAhead, "checkpoint, ahead"},
        {Cue::CheckpointBehind, "checkpoint, behind"}, {Cue::Finish, "finish"}, {Cue::PersonalBest, "personal best"}, {Cue::Reset, "reset"},
        {Cue::Save, "save"}, {Cue::MenuMove, "menu move"}, {Cue::MenuSelect, "menu select"}, {Cue::MenuAdjust, "menu adjust"}, {Cue::MenuBack, "menu back"}};
    for (const auto& [cue, name] : cues) tape.mark(name), m.play(cue), tape.wait(cue == Cue::Finish || cue == Cue::PersonalBest ? 4.0f : 1.2f);
    tape.mark("music");
    m.setVolumes({1, 1, 1, 1, 1});
    tape.wait(60);
    tape.mark("end");
    return tape.save(argv[1]) ? 0 : 1;
}
