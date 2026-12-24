#pragma once
#include <memory>

#include "audio/mixer.h"

namespace strafe {

// Plays a Mixer through the current output device and follows the device when it changes.
class SoundOutput {
public:
    explicit SoundOutput(audio::Mixer& mixer);
    ~SoundOutput();
    void start();
    void stop();  // fades out first

private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

}  // namespace strafe
