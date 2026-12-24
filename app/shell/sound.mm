#include "shell/sound.h"

#import <AVFAudio/AVFAudio.h>

namespace strafe {

struct SoundOutput::Impl {
    audio::Mixer& mixer;
    AVAudioEngine* engine = [AVAudioEngine new];
    AVAudioSourceNode* source = nil;
    id observer = nil;

    bool connect() {
        // The mixer always runs at its own rate. The engine converts to whatever the device wants.
        AVAudioFormat* format = [[AVAudioFormat alloc] initStandardFormatWithSampleRate:audio::kSampleRate channels:2];
        [engine connect:source to:engine.mainMixerNode format:format];
        NSError* error = nil;
        if ([engine startAndReturnError:&error]) return true;
        NSLog(@"No sound: %@", error.localizedDescription);
        return false;
    }
};

SoundOutput::SoundOutput(audio::Mixer& mixer) : impl_(new Impl{.mixer = mixer}) {
    audio::Mixer* m = &mixer;
    impl_->source = [[AVAudioSourceNode alloc]
        initWithRenderBlock:^OSStatus(BOOL*, const AudioTimeStamp*, AVAudioFrameCount frames, AudioBufferList* out) {
          m->render(static_cast<float*>(out->mBuffers[0].mData), static_cast<float*>(out->mBuffers[1].mData), int(frames));
          return noErr;
        }];
    [impl_->engine attachNode:impl_->source];
    Impl* impl = impl_.get();
    impl_->observer = [NSNotificationCenter.defaultCenter addObserverForName:AVAudioEngineConfigurationChangeNotification
                                                                      object:impl_->engine
                                                                       queue:NSOperationQueue.mainQueue
                                                                  usingBlock:^(NSNotification*) { impl->connect(); }];
}

SoundOutput::~SoundOutput() {
    [NSNotificationCenter.defaultCenter removeObserver:impl_->observer];
    [impl_->engine stop];
}

void SoundOutput::start() {
    impl_->mixer.setRunning(true);
    impl_->connect();
}

void SoundOutput::stop() {
    if (!impl_->engine.running) return;
    impl_->mixer.setRunning(false);
    for (int i = 0; i < 40 && !impl_->mixer.silent(); ++i) [NSThread sleepForTimeInterval:0.01];
    [impl_->engine stop];
}

}  // namespace strafe
