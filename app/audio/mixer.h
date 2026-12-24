#pragma once
// Everything the player hears. The game thread sets the scene and posts cues, the audio thread
// calls render(). Neither ever waits for the other.
#include <array>
#include <atomic>
#include <mutex>

#include "audio/music.h"
#include "audio/sounds.h"

namespace strafe::audio {

enum class Cue : uint8_t {
    Step, Jump, Land,
    Start, Checkpoint, CheckpointAhead, CheckpointBehind, Finish, PersonalBest, Reset, Save,
    MenuMove, MenuSelect, MenuBack, MenuAdjust
};

struct Volumes {
    float master = 0.8f, effects = 0.8f, wind = 0.7f, music = 0.45f, menu = 0.7f;
};

struct Scene {
    float speed = 0;     // 3D, units per second
    float surf = 0;      // 0 or 1: touching a ramp
    float surfTilt = 0;  // -1 ramp on the left, 1 on the right
    bhop::bmap::SurfaceKind surface = bhop::bmap::SurfaceKind::Stone;
    bool audible = false;  // false while paused or in menus: the world goes quiet, music stays
};

class Mixer {
public:
    explicit Mixer(uint32_t seed = 1);

    // Any thread but the audio thread.
    void setVolumes(const Volumes& volumes);
    void setScene(const Scene& scene);
    void play(Cue cue, float strength = 1, bhop::bmap::SurfaceKind surface = bhop::bmap::SurfaceKind::Stone);
    void setRunning(bool running) { running_ = running; }  // fades the whole output in or out

    // Audio thread.
    void render(float* left, float* right, int frames);
    bool silent() const { return silent_; }  // after setRunning(false) has faded out

private:
    enum class Bus : uint8_t { World, Menu };
    struct Message {
        Cue cue;
        bhop::bmap::SurfaceKind surface;
        float strength;
    };
    struct Voice {
        const Sample* sample = nullptr;
        double position = 0;  // negative while it waits
        float rate = 1, left = 0, right = 0, send = 0;
        Bus bus = Bus::World;
    };

    void start(const Message& message);
    void startVoice(const Sample& sample, Bus bus, float level, float rate, float side, float send, float delay = 0);
    const Sample& vary(const std::array<Sample, kVariations>& set);
    Stereo playWind(float speed);
    Stereo playSurf(float speed);

    const SoundBank bank_ = makeSounds();
    Music music_;
    Random random_;

    std::atomic<float> speed_{0}, surf_{0}, surfTilt_{0};
    std::atomic<uint32_t> surface_{0};
    std::atomic<bool> audible_{false}, running_{true}, silent_{false};
    std::atomic<float> master_, effects_, wind_, musicLevel_, menu_;

    static constexpr size_t kQueue = 64;
    std::mutex writing_;  // the menus and the game both play sounds
    std::array<Message, kQueue> queue_{};
    std::atomic<size_t> written_{0}, read_{0};

    std::array<Voice, 40> voices_{};
    int lastVariation_ = 0;
    uint64_t clock_ = uint64_t(kSampleRate), landedAt_ = 0;  // in samples

    Smooth smoothMaster_{0.05f}, smoothEffects_{0.05f}, smoothWind_{0.05f}, smoothMusic_{0.2f}, smoothMenu_{0.05f};
    Smooth smoothWorld_{0.12f}, smoothRunning_{0.03f}, smoothSpeed_{0.09f}, smoothTilt_{0.12f}, energy_{2.0f};
    float surfLevel_ = 0;
    std::array<Smooth, kSurfaces> surfaceMix_{Smooth{0.06f}, Smooth{0.06f}, Smooth{0.06f}, Smooth{0.06f}};

    PinkNoise windLeft_{11}, windRight_{23};
    Filter bodyLeft_, bodyRight_, airLeft_, airRight_, whistleLeft_, whistleRight_;
    LowPass buffetLeft_{70}, buffetRight_{70}, gust_{0.5f}, flutter_{7};

    Random surfRandom_{98};
    PinkNoise surfLeft_{72}, surfRight_{86};
    Wander surfPressure_{0.9f}, surfShift_{5}, surfGrain_{38}, surfColour_{0.6f};
    struct SurfSide {
        Filter low, mid, soft, cut{130, 0.7f};
    };
    SurfSide surfSides_[2];
    std::array<Filter, 3> metalRing_, glassRing_;
    Filter woodRing_{240, 6};
    int control_ = 0;

    Reverb room_{1.5f, 4200};
    Limiter limiter_;
};

}  // namespace strafe::audio
