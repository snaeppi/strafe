#include "shell/game_loop.h"

#import <AppKit/AppKit.h>
#import <Metal/Metal.h>
#include <mach/mach_time.h>
#include <pthread.h>
#include <sys/event.h>
#include <unistd.h>

#include <mutex>

#include "bhop/renderer.h"
#include "game/pacing.h"
#include "game/units.h"
#import "shell/frame_target.h"
#include "shell/hud.h"
#include "shell/mailbox.h"
#include "shell/picture.h"

using strafe::GameLoop;

namespace strafe {
namespace {

constexpr float kIdleRate = 40;  // enough for a still picture under a menu

// Wakes the thread within 0.1 ms. The plain calls let the system add a quarter of the wait to save
// power, which is 1.8 ms too late when the wait is 7 ms.
class ExactTimer {
public:
    ExactTimer() {
        mach_timebase_info_data_t base;
        mach_timebase_info(&base);
        ticksPerSecond_ = 1e9 * base.denom / base.numer;
    }
    ~ExactTimer() { close(queue_); }
    ExactTimer(const ExactTimer&) = delete;
    ExactTimer& operator=(const ExactTimer&) = delete;

    void sleepUntil(CFTimeInterval time) const {
        struct kevent64_s timer, fired;
        EV_SET64(&timer, 1, EVFILT_TIMER, EV_ADD | EV_ONESHOT, NOTE_MACHTIME | NOTE_ABSOLUTE | NOTE_CRITICAL, uint64_t(time * ticksPerSecond_), 0, 0, 0);
        kevent64(queue_, &timer, 1, &fired, 1, 0, nullptr);
    }

private:
    int queue_ = kqueue();
    double ticksPerSecond_;
};

void raiseThreadPriority() {
    // Above the ordinary quality-of-service range, below the audio threads. Apple's advice for games.
    sched_param priority{};
    priority.sched_priority = 47;
    pthread_setschedparam(pthread_self(), SCHED_RR, &priority);
}

}  // namespace

// Written by the GPU and display callbacks, some of which arrive after the loop has ended. Each
// callback therefore holds a reference.
struct Measurements {
    std::atomic<float> gpuMs{0};  // of the last frame, 0 while none is known

    void setRefresh(double refresh) {
        const std::lock_guard lock(mutex);
        queue = DisplayQueue(refresh);
    }
    bool hasRoom(double due) {
        const std::lock_guard lock(mutex);
        return queue.hasRoom(due);
    }
    // Returns the index of the frame for update().
    size_t begin(double due, double now) {
        const std::lock_guard lock(mutex);
        queue.add(due, now);
        if (records.size() >= limit) return SIZE_MAX;
        records.push_back({.target = due});
        return records.size() - 1;
    }
    void finished(size_t index, double due, double time, float gpu) {
        gpuMs = gpu;
        const std::lock_guard lock(mutex);
        queue.finished(due, time, gpu * 0.001);
        if (index < records.size()) records[index].gpuMs = gpu, records[index].finished = time;
    }
    void shown(size_t index, double due, double time) {
        const std::lock_guard lock(mutex);
        queue.shown(due, time);
        if (index < records.size()) records[index].presented = time;
    }
    template <class Change>
    void update(size_t index, Change change) {
        const std::lock_guard lock(mutex);
        if (index < records.size()) change(records[index]);
    }
    void restart(size_t frames) {
        const std::lock_guard lock(mutex);
        records.clear();
        records.reserve(frames);
        limit = frames;
    }
    std::vector<FrameRecord> take() {
        const std::lock_guard lock(mutex);
        limit = 0;
        return std::exchange(records, {});
    }

private:
    std::mutex mutex;
    DisplayQueue queue{1 / 60.0};
    std::vector<FrameRecord> records;
    size_t limit = 0;
};

struct GameLoop::Impl {
    CAMetalLayer* layer;
    std::function<void(GameEvent)> notify;
    std::atomic<float>& headroom;
    std::atomic<int>& refreshesPerFrame;
    id<MTLDevice> device = layer.device;

    // Written by other threads.
    Mailbox<std::function<void(Impl&)>> work;
    Mailbox<InputEvent> events;

    // Game thread only.
    Game game;
    std::unique_ptr<bhop::Renderer> renderer;
    std::string loadedMap;
    Hud hud{device};
    Settings settings;
    Drawable drawable;
    Rhythm rhythm;
    ExactTimer timer;
    CAMetalDisplayLink* link = nil;
    StrafeFrameTarget* target = nil;
    std::vector<std::function<void(Impl&)>> workNow;
    std::vector<InputEvent> eventsNow;
    bool idle = false;
    double lead = 0;    // smoothed time from sampling input to the picture on the display
    FrameCost cost;
    double stated = 0;  // when the display link last said a frame would be shown
    double drawnFor = 0;  // the refresh of the last one
    FrameRate rate;
    double rateSince = 0;
    int rateFrames = 0;

    std::shared_ptr<Measurements> measured = std::make_shared<Measurements>();

    NSThread* thread = nil;

    Impl(CAMetalLayer* l, audio::Mixer& mixer, std::function<void(GameEvent)> n, std::atomic<float>& h, std::atomic<int>& r)
        : layer(l), notify(std::move(n)), headroom(h), refreshesPerFrame(r), game(mixer, [this](GameEvent e) {
              dispatch_async(dispatch_get_main_queue(), [f = notify, e = std::move(e)] { f(e); });
          }) {}

    void run() {
        raiseThreadPriority();
        std::string error;
        renderer = bhop::Renderer::create(device, layer.pixelFormat, error);
        if (!renderer) {
            NSLog(@"Cannot start the renderer: %s", error.c_str());
            exit(1);
        }
        target = [[StrafeFrameTarget alloc] initWithFrame:^(CAMetalDisplayLinkUpdate* update) { frame(update); }];
        link = [[CAMetalDisplayLink alloc] initWithMetalLayer:layer];
        link.delegate = target;
        link.preferredFrameLatency = 1;
        applyFrameRate();
        [link addToRunLoop:NSRunLoop.currentRunLoop forMode:NSDefaultRunLoopMode];
        // The timer keeps requests flowing while the display link does not call. That is so while it is
        // paused, and while all buffers are in use, because something covers the picture.
        NSTimer* requests = [NSTimer timerWithTimeInterval:0.05 repeats:YES block:^(NSTimer*) { doWork(); }];
        [NSRunLoop.currentRunLoop addTimer:requests forMode:NSDefaultRunLoopMode];
        while (!NSThread.currentThread.cancelled)
            @autoreleasepool {
                [NSRunLoop.currentRunLoop runMode:NSDefaultRunLoopMode beforeDate:[NSDate dateWithTimeIntervalSinceNow:0.2]];
            }
        [requests invalidate];
        [link invalidate];
        renderer->waitIdle();
        renderer.reset();
    }

    void applyFrameRate() {
        const float full = float(drawable.refreshRate);
        link.preferredFrameRateRange = idle ? CAFrameRateRangeMake(20, kIdleRate, kIdleRate) : CAFrameRateRangeMake(full, full, full);
        measured->setRefresh(1 / drawable.refreshRate);
        startTiming();
    }

    double interval() const { return refreshesPerFrame / drawable.frameRate; }  // from one frame to the next

    // After a change of scene or pace the old frames say nothing about the next ones.
    void startTiming() {
        cost = {};
        lead = 0;
        measured->gpuMs = 0;
    }

    void doWork() {
        work.take(workNow);
        for (const auto& w : workNow) w(*this);
        workNow.clear();
    }

    void frame(CAMetalDisplayLinkUpdate* update) {
        const CFTimeInterval woke = CACurrentMediaTime();
        doWork();
        const CFTimeInterval worked = CACurrentMediaTime() - woke;

        const double refresh = 1 / drawable.refreshRate;
        double due = honestDue(update.targetPresentationTimestamp, stated, refresh);
        stated = update.targetPresentationTimestamp;
        // At a lower rate the display link still calls for every refresh, and some are left out here.
        // Asked for 60 on a ProMotion display, it would shift by half refreshes and call up to 4 ms late.
        if (!idle && interval() > 1.5 * refresh) {
            due = reachableDue(woke, due, refresh, cost.expected());
            if (due < drawnFor + interval() - refresh / 2) return;
        }

        // Read the input as late as the frame's own work allows.
        const CFTimeInterval latest = latestSample(woke, due, refresh, interval(), cost.expected());
        if (cost.expected() > 0 && latest > CACurrentMediaTime()) timer.sleepUntil(latest);
        if (!idle && !measured->hasRoom(due)) return;
        drawnFor = due;

        const CFTimeInterval sampled = CACurrentMediaTime();
        events.take(eventsNow);
        for (const InputEvent& e : eventsNow) game.push(e);

        // Motion follows the evenly spaced display times. The lead moves slowly, so that jitter in
        // when this thread wakes up never reaches the picture.
        const double wanted = due - sampled;
        lead = lead <= 0 || std::abs(wanted - lead) > 2 * interval() ? wanted : lead + (wanted - lead) * 0.02;
        const GamePicture picture = game.frame(due - lead);

        id<CAMetalDrawable> image = update.drawable;
        const std::shared_ptr<Measurements> m = measured;
        const size_t index = m->begin(due, sampled);
        [image addPresentedHandler:[m, index, due](id<MTLDrawable> d) { m->shown(index, due, d.presentedTime); }];
        const bhop::Overlay overlay = hud.build(picture.hud, settings, rate, drawable);
        renderer->draw(image.texture, image, viewOf(picture, settings, sampled), figureOf(picture), overlay,
                       renderSettings(settings, headroom.load(std::memory_order_relaxed), drawable), [m, index, due](const bhop::FrameStats& s) {
                           m->finished(index, due, CACurrentMediaTime(), float(s.gpuMs));
                       });
        const double committed = CACurrentMediaTime();
        const double cpu = committed - sampled + worked;
        m->update(index, [&](FrameRecord& r) { r.cpuMs = cpu * 1000, r.woke = woke, r.sampled = sampled, r.committed = committed; });
        if (const double gpu = m->gpuMs * 0.001; gpu > 0) cost.add(cpu + gpu, interval());
        countFrame(sampled);
        if (idle) return;
        const int every = rhythm.refreshesPerFrame(sampled, m->gpuMs * 0.001, 1 / drawable.frameRate);
        if (every == refreshesPerFrame) return;
        refreshesPerFrame = every;
        applyFrameRate();
    }

    void countFrame(double now) {
        ++rateFrames;
        if (now - rateSince < 0.5) return;
        rate = {.perSecond = rateSince > 0 ? float(rateFrames / (now - rateSince)) : 0, .gpuMs = measured->gpuMs};
        rateFrames = 0;
        rateSince = now;
    }
};

GameLoop::GameLoop(CAMetalLayer* layer, audio::Mixer& mixer, std::function<void(GameEvent)> notify)
    : impl_(std::make_unique<Impl>(layer, mixer, std::move(notify), headroom_, refreshesPerFrame_)) {}

GameLoop::~GameLoop() { stop(); }

std::optional<bhop::Replay> GameLoop::stop() {
    [impl_->thread cancel];
    while (impl_->thread && !impl_->thread.finished) [NSThread sleepForTimeInterval:0.005];
    impl_->thread = nil;
    return impl_->game.attempt();
}

void GameLoop::start() {
    Impl* impl = impl_.get();
    impl_->thread = [[NSThread alloc] initWithBlock:^{ impl->run(); }];
    impl_->thread.name = @"Game";
    impl_->thread.stackSize = 4 << 20;
    [impl_->thread start];
}

void GameLoop::post(std::function<void(Game&)> work) {
    impl_->work.post([w = std::move(work)](Impl& i) { w(i.game); });
}

void GameLoop::setSettings(const Settings& settings) {
    impl_->work.post([settings](Impl& i) {
        i.settings = settings;
        i.game.apply(settings);
    });
}

void GameLoop::setDrawable(const Drawable& drawable) {
    impl_->work.post([drawable](Impl& i) {
        if (drawable == i.drawable) return;
        i.drawable = drawable;
        i.layer.drawableSize = CGSizeMake(drawable.pixels.width, drawable.pixels.height);
        i.rhythm = {};
        i.refreshesPerFrame = 1;
        i.applyFrameRate();
    });
}

void GameLoop::setIdle(bool idle) {
    impl_->work.post([idle](Impl& i) {
        i.idle = idle;
        i.applyFrameRate();
    });
}

void GameLoop::setSuspended(bool suspended) {
    impl_->work.post([suspended](Impl& i) {
        i.link.paused = suspended;
        i.startTiming();
    });
}

void GameLoop::input(const InputEvent& event) { impl_->events.post(event); }

void GameLoop::loadMap(const std::string& path, std::function<void(Game&)> ready, std::function<void(std::string)> failed) {
    impl_->work.post([=](Impl& i) {
        std::string error;
        if (path != i.loadedMap) {
            i.renderer->waitIdle();
            if (!i.renderer->loadMap(path, error)) {
                dispatch_async(dispatch_get_main_queue(), [failed, error] { failed(error); });
                return;
            }
            i.loadedMap = path;
        }
        ready(i.game);
        i.startTiming();
    });
}

void GameLoop::record(size_t frames) {
    impl_->measured->restart(frames);
}

std::vector<FrameRecord> GameLoop::takeRecords() { return impl_->measured->take(); }

}  // namespace strafe
