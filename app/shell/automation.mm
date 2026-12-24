#include "shell/automation.h"

#import <IOKit/hidsystem/IOLLEvent.h>
#import <Metal/Metal.h>
#include <mach/mach.h>

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <map>

#include "bhop/renderer.h"
#include "shell/capture.h"
#include "shell/hud.h"
#include "shell/picture.h"
#include "shell/store.h"

namespace strafe {
namespace {

constexpr double kWarmUp = 1;       // seconds before measuring starts
constexpr size_t kTail = 6;         // frames at the end that may still be on their way to the display
constexpr double kFades = 0.8;      // screens need this long to appear
constexpr PanelShape kBuiltIn = {{3024, 1964}, 64};

[[noreturn]] void fail(const std::string& why) {
    fprintf(stderr, "%s\n", why.c_str());
    exit(1);
}

void after(double seconds, void (^work)(void)) {
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, int64_t(seconds * NSEC_PER_SEC)), dispatch_get_main_queue(), work);
}

NSDictionary* json(const Percentiles& p) {
    return @{@"p50" : @(p.p50), @"p90" : @(p.p90), @"p99" : @(p.p99), @"p99.9" : @(p.p999), @"max" : @(p.max), @"mean" : @(p.mean)};
}

NSDictionary* json(const FrameReport& r) {
    return @{@"frames" : @(r.frames), @"cpu_ms" : json(r.cpu), @"gpu_ms" : json(r.gpu), @"present_interval_ms" : json(r.interval),
             @"input_to_display_ms" : json(r.inputAge), @"missed_frames" : @(r.missed), @"missed_share" : @(r.missedShare),
             @"never_shown" : @(r.neverShown), @"late_frames" : @(r.late), @"over_budget_share" : @(r.overBudgetShare)};
}

double footprintMegabytes() {
    task_vm_info_data_t info;
    mach_msg_type_number_t count = TASK_VM_INFO_COUNT;
    if (task_info(mach_task_self(), TASK_VM_INFO, task_info_t(&info), &count) != KERN_SUCCESS) return 0;
    return double(info.phys_footprint) / (1 << 20);
}

bool writeJson(NSDictionary* values, const std::string& path) {
    NSData* data = [NSJSONSerialization dataWithJSONObject:values options:NSJSONWritingPrettyPrinted | NSJSONWritingSortedKeys error:nil];
    return [data writeToFile:@(path.c_str()) atomically:YES];
}

// Every frame, next to the results in `path`.
void writeFrames(const std::string& path, const std::string& run, const std::vector<FrameRecord>& frames) {
    const std::string list = path.substr(0, path.rfind('.')) + run + "-frames.csv";
    if (!(std::ofstream(list) << timeline(frames))) fail("cannot write " + list);
}

// Keys go to this app's own queue. Nothing else on the computer sees them.
void postKey(NSWindow* window, KeyCode key, bool down) {
    static const std::map<KeyCode, NSUInteger> kModifiers = {{0x38, NX_SHIFTMASK | NX_DEVICELSHIFTKEYMASK}, {0x3B, NX_CONTROLMASK | NX_DEVICELCTLKEYMASK},
                                                             {0x3A, NX_ALTERNATEMASK | NX_DEVICELALTKEYMASK}, {0x37, NX_COMMANDMASK | NX_DEVICELCMDKEYMASK}};
    static NSUInteger held = 0;
    const double now = CACurrentMediaTime();
    if (key >= kMouseButtonBase) return;
    const auto modifier = kModifiers.find(key);
    const bool changes = modifier != kModifiers.end();
    if (changes) held = down ? held | modifier->second : held & ~modifier->second;
    const std::string name = keyName(key);
    NSString* text = name.size() == 1 ? @(name.c_str()).lowercaseString : @"";
    [NSApp postEvent:[NSEvent keyEventWithType:changes ? NSEventTypeFlagsChanged : down ? NSEventTypeKeyDown : NSEventTypeKeyUp location:NSZeroPoint
                                 modifierFlags:held timestamp:now windowNumber:window.windowNumber context:nil
                                    characters:text charactersIgnoringModifiers:text isARepeat:NO keyCode:key]
             atStart:NO];
}

// Moves the real pointer over the window and presses its buttons. A click that arrives without the
// pointer is not what a player does: menus once highlighted what the pointer was over and then
// ignored the click. If the system lets this program send events, they take the same way as those of
// a real mouse. Otherwise the pointer still moves, and the buttons go to the app's own queue, where
// NSEvent cannot say which button it was: a binding then takes a right click for a left one.
class Hand {
public:
    explicit Hand(NSWindow* window) : window_(window) {
        if (!real_) fprintf(stderr, "Real clicks need the accessibility permission. These go to the app's own queue.\n");
    }

    // x and y are points from the top left of the window.
    void moveTo(float x, float y, bool pressed = false) {
        at_ = NSMakePoint(x, NSHeight(window_.contentView.bounds) - y);
        if (!real_) CGWarpMouseCursorPosition(onScreen());
        send(pressed ? NSEventTypeLeftMouseDragged : NSEventTypeMouseMoved, false);
    }
    void press(bool down, bool right = false) {
        if (right) send(down ? NSEventTypeRightMouseDown : NSEventTypeRightMouseUp, true);
        else send(down ? NSEventTypeLeftMouseDown : NSEventTypeLeftMouseUp, false);
    }
    void scroll(int notches) {
        CGEventRef event = CGEventCreateScrollWheelEvent(nullptr, kCGScrollEventUnitLine, 1, notches);
        NSView* content = window_.contentView;
        if (real_) CGEventPost(kCGHIDEventTap, event);
        else [[content hitTest:[content.superview convertPoint:at_ fromView:nil]] scrollWheel:[NSEvent eventWithCGEvent:event]];
        CFRelease(event);
    }
    NSPoint position() const { return NSMakePoint(at_.x, NSHeight(window_.contentView.bounds) - at_.y); }

private:
    CGPoint onScreen() const {
        const NSPoint point = [window_ convertPointToScreen:at_];
        return CGPointMake(point.x, NSMaxY(NSScreen.screens.firstObject.frame) - point.y);
    }
    void send(NSEventType type, bool right) {
        if (real_) {
            CGEventRef event = CGEventCreateMouseEvent(nullptr, CGEventType(type), onScreen(), right ? kCGMouseButtonRight : kCGMouseButtonLeft);
            CGEventSetIntegerValueField(event, kCGMouseEventClickState, 1);
            CGEventPost(kCGHIDEventTap, event);
            CFRelease(event);
            return;
        }
        [NSApp postEvent:[NSEvent mouseEventWithType:type location:at_ modifierFlags:0 timestamp:CACurrentMediaTime() windowNumber:window_.windowNumber
                                             context:nil eventNumber:0 clickCount:1 pressure:type == NSEventTypeLeftMouseDown]
                 atStart:NO];
    }

    NSWindow* window_;
    NSPoint at_ = NSZeroPoint;
    const bool real_ = CGPreflightPostEventAccess();
};

void moveMouse(SFGameView* view, float dx, float dy) {
    CGEventRef event = CGEventCreateMouseEvent(nullptr, kCGEventMouseMoved, CGPointZero, kCGMouseButtonLeft);
    CGEventSetTimestamp(event, clock_gettime_nsec_np(CLOCK_UPTIME_RAW));
    CGEventSetDoubleValueField(event, kCGEventUnacceleratedPointerMovementX, double(dx));
    CGEventSetDoubleValueField(event, kCGEventUnacceleratedPointerMovementY, double(dy));
    [view mouseMoved:[NSEvent eventWithCGEvent:event]];
    CFRelease(event);
}

double secondsOf(const bhop::Replay& run) { return double(run.commands.size()) * bhop::preset(run.preset).tick; }

// A recorded run that reaches the finish of this build of the map. Anything less would measure a
// player who stands around, so it ends the test.
bhop::Replay completeRun(const MapEntry& map, const std::string& path) {
    std::optional<bhop::Replay> run = bhop::loadReplay(path);
    if (!run) fail("cannot read the replay " + path);
    std::string error;
    const std::shared_ptr<const Course> course = loadCourse(map.path, error);
    if (!course) fail(error);
    if (run->ticks == 0 || !retrace(course->world, *run)) fail(path + " does not reach the finish of " + map.name);
    return std::move(*run);
}

}  // namespace

void Automation::run() {
    const bool measures = !stage_.options->benchmark.empty();
    if (!measures && stage_.options->soakMinutes == 0) return visit();
    // Without the focus the game pauses, and the run would never end.
    [NSNotificationCenter.defaultCenter addObserverForName:NSApplicationDidResignActiveNotification object:nil queue:nil
                                                usingBlock:^(NSNotification*) { fail("another window took the focus, so the measurement is not valid"); }];
    if (measures) return benchmark();
    for (const MapEntry& map : *stage_.maps)
        if (!map.route.empty()) soakRuns_.push_back({&map, completeRun(map, map.route)});
    if (soakRuns_.empty()) fail("no map has a recorded run");
    soakStart_ = CACurrentMediaTime();
    soakNext();
}

void Automation::handle(const GameEvent& event) {
    if (!std::holds_alternative<ScriptFinished>(event)) return;
    if (!stage_.options->benchmark.empty()) after(0.2, ^{ finishBenchmark(); });
    else if (stage_.options->soakMinutes > 0) soakMeasured();
}

// MARK: Benchmark

void Automation::benchmark() {
    const std::string& path = stage_.options->benchmark;
    const std::optional<bhop::Replay> replay = bhop::loadReplay(path);
    if (!replay) fail("cannot read the replay " + path);
    const MapEntry* map = stage_.find(stage_.options->map.empty() ? replay->map : stage_.options->map);
    if (!map) fail("the replay needs the map " + replay->map + ", which was not found");
    replay_ = completeRun(*map, path);
    const double seconds = secondsOf(replay_);
    if (seconds < kWarmUp + 1) fail("the replay is too short to measure");
    stage_.playScript(*map, replay_, [this, seconds] { after(kWarmUp, ^{ stage_.loop->record(framesIn(seconds)); }); });
}

// Room for that many, at the fastest the screen goes.
size_t Automation::framesIn(double seconds) const { return size_t(seconds * 1.1 * stage_.view.drawable.refreshRate); }

void Automation::finishBenchmark() {
    std::vector<FrameRecord> frames = stage_.loop->takeRecords();
    frames.resize(frames.size() - std::min(frames.size(), kTail));
    NSScreen* screen = stage_.window.screen;
    const Drawable& drawable = stage_.view.drawable;
    const FrameReport report = summarise(frames, 1 / drawable.frameRate);
    double load[3] = {};
    getloadavg(load, 3);
    const char* kThermal[] = {"nominal", "fair", "serious", "critical"};
    NSMutableDictionary* out = [json(report) mutableCopy];
    [out addEntriesFromDictionary:@{
        @"map" : @(replay_.map.c_str()),
        @"width" : @(stage_.view.metalLayer.drawableSize.width),
        @"height" : @(stage_.view.metalLayer.drawableSize.height),
        @"picture" : [NSString stringWithFormat:@"%dx%d", drawable.picture.size.width, drawable.picture.size.height],
        @"refresh_hz" : @(drawable.refreshRate),
        @"wanted_fps" : @(drawable.frameRate),
        @"refreshes_per_frame" : @(stage_.loop->refreshesPerFrame()),
        @"edr_headroom" : @(screen.maximumExtendedDynamicRangeColorComponentValue),
        @"window_visible" : @((stage_.window.occlusionState & NSWindowOcclusionStateVisible) != 0),
        @"app_active" : @(NSApp.active),
        @"load_average" : @(load[0]),
        @"thermal_state" : @(kThermal[size_t(NSProcessInfo.processInfo.thermalState)]),
        @"low_power_mode" : @(NSProcessInfo.processInfo.lowPowerModeEnabled),
    }];
    const std::string& path = stage_.options->out;
    if (!writeJson(out, path)) fail("cannot write " + path);
    writeFrames(path, "", frames);
    printf("%zu frames  GPU p50 %.2f p99 %.2f ms  CPU p99 %.2f ms  interval p50 %.2f p99 %.2f ms  missed %zu (%.2f%%)\n", report.frames, report.gpu.p50,
           report.gpu.p99, report.cpu.p99, report.interval.p50, report.interval.p99, report.missed, report.missedShare * 100);
    fflush(stdout);
    [NSApp terminate:nil];
}

// MARK: Visiting a screen

void Automation::visit() {
    const Options& o = *stage_.options;
    const auto ready = [this] { after(kFades, ^{ press(0); }); };
    if (!o.menu.empty()) return stage_.showMenu(o.menu, ready);
    const MapEntry* map = o.map.empty() ? nullptr : stage_.find(o.map);
    if (!map) fail("--press needs --map or --menu");
    stage_.play(*map, ready);
}

void Automation::press(size_t index) {
    if (index == stage_.options->press.size()) return leave();
    const Step& step = stage_.options->press[index];
    for (const KeyCode key : step.keys) postKey(stage_.window, key, true);
    const double seconds = std::max(step.seconds, useMouse(step));
    after(seconds, ^{
      for (const KeyCode key : stage_.options->press[index].keys) postKey(stage_.window, key, false);
      after(0.05, ^{ press(index + 1); });
    });
}

// Returns the seconds it takes.
double Automation::useMouse(const Step& step) {
    using enum Step::Mouse;
    if (step.mouse == None) return 0;
    const Step s = step;
    if (s.mouse == Turn) {
        constexpr double kInterval = 0.004;
        const int moves = std::max(1, int(s.seconds / kInterval));
        for (int i = 0; i < moves; ++i) after(i * kInterval, ^{ moveMouse(stage_.view, s.x / float(moves), s.y / float(moves)); });
        return s.seconds;
    }
    static Hand hand(stage_.window);
    constexpr double kReach = 0.2, kHold = 0.08, kSettle = 0.3;
    const bool right = s.mouse == RightClick;
    switch (s.mouse) {
        case Scroll: hand.scroll(int(s.y)); return kSettle;
        case Drag: {
            constexpr int kMoves = 20;
            const NSPoint from = hand.position();
            hand.press(true);
            for (int i = 1; i <= kMoves; ++i)
                after(kReach + i * 0.016, ^{ hand.moveTo(float(from.x) + (s.x - float(from.x)) * float(i) / kMoves, float(from.y) + (s.y - float(from.y)) * float(i) / kMoves, true); });
            after(2 * kReach + kMoves * 0.016, ^{ hand.press(false); });
            return 2 * kReach + kMoves * 0.016 + kSettle;
        }
        default:
            hand.moveTo(s.x - 4, s.y);
            after(kReach / 2, ^{ hand.moveTo(s.x, s.y); });
            if (s.mouse == Move) return kSettle;
            after(kReach, ^{ hand.press(true, right); });
            after(kReach + kHold, ^{ hand.press(false, right); });
            return kReach + kHold + kSettle;
    }
}

void Automation::leave() {
    after(kFades, ^{
      const std::string& path = stage_.options->screenshot;
      if (!path.empty() && !saveWindow(stage_.window, path)) fail("cannot save " + path);
      [NSApp terminate:nil];
    });
}

// MARK: Soak

void Automation::soakNext() {
    const SoakRun& next = soakRuns_[soakMap_++ % soakRuns_.size()];
    replay_ = next.run;
    stage_.playScript(*next.map, replay_, [this] { stage_.loop->record(framesIn(secondsOf(replay_))); });
}

void Automation::soakMeasured() {
    std::vector<FrameRecord> frames = stage_.loop->takeRecords();
    frames.resize(frames.size() - std::min(frames.size(), kTail));
    const FrameReport r = summarise(frames, 1 / stage_.view.drawable.frameRate);
    const double minutes = (CACurrentMediaTime() - soakStart_) / 60, memory = footprintMegabytes();
    printf("%6.1f min  %-24s %6zu frames  missed %zu  GPU p99 %.2f ms  memory %.0f MB\n", minutes, replay_.map.c_str(), r.frames, r.missed, r.gpu.p99, memory);
    fflush(stdout);
    [soakLog_ addObject:@{@"minutes" : @(minutes), @"map" : @(replay_.map.c_str()), @"memory_mb" : @(memory), @"frames" : json(r)}];
    if (!stage_.options->out.empty()) writeFrames(stage_.options->out, "-" + std::to_string(soakMap_) + "-" + replay_.map, frames);
    if (minutes >= stage_.options->soakMinutes) {
        if (!stage_.options->out.empty()) writeJson(@{@"runs" : soakLog_}, stage_.options->out);
        [NSApp terminate:nil];
        return;
    }
    static const std::array<const char*, 4> kScreens = {"maps", "settings", "settings-video", "title"};
    stage_.showMenu(kScreens[soakMap_ % kScreens.size()], [this] { after(3, ^{ soakNext(); }); });
}

// MARK: Pictures without a window

int renderPicture(const Options& options, const std::string& mapsFolder) {
    std::optional<bhop::Replay> replay;
    if (!options.replay.empty() && !(replay = bhop::loadReplay(options.replay))) fail("cannot read the replay " + options.replay);
    std::string path = options.map.empty() ? mapsFolder + "/" + replay->map : options.map;
    if (!path.ends_with(".bmap")) path = (path.find('/') == std::string::npos ? mapsFolder + "/" + path : path) + "/map.bmap";

    std::string error;
    const std::optional<MapEntry> entry = readMap(path);
    const std::shared_ptr<const Course> course = loadCourse(path, error, entry ? entry->stages : StageNames{});
    if (!course) fail(error);
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    const std::unique_ptr<bhop::Renderer> renderer = bhop::Renderer::create(device, MTLPixelFormatRGBA16Float, error);
    if (!renderer || !renderer->loadMap(path, error)) fail(error);

    const Settings settings = options.data.empty() ? Settings{} : Store(options.data).loadSettings();
    const PanelShape panel = options.size.height > 0 ? PanelShape{options.size} : kBuiltIn;
    const Drawable drawable = drawableFor(panel, settings.picture(), 120, 120);
    GamePicture picture;
    audio::Mixer mixer;
    Game game(mixer, [](GameEvent) {});
    const bool thumbnail = !options.thumbnail.empty();
    if (thumbnail) {
        const std::optional<bhop::Replay> route = bhop::loadReplay(path.substr(0, path.rfind('/')) + "/route.replay");
        const Track track = route ? simulate(course->world, *route) : Track{};
        const CameraPose pose = entry && entry->view ? *entry->view : ScenicCamera(course->world, route ? &track : nullptr).thumbnail();
        picture.eye = pose.eye, picture.yaw = pose.yaw, picture.pitch = pose.pitch;
    } else {
        bhop::Replay script = replay.value_or(bhop::Replay{.map = course->name, .preset = course->preset, .ticks = 0, .commands = {}});
        const float tick = bhop::preset(script.preset).tick;
        if (!replay) {
            bhop::Command idle;
            idle.yaw = course->world.data().spawns.front().yaw;
            script.commands.assign(size_t(options.atTick) + 1, idle);
        }
        game.playScript(course, script, {});
        // Real frames, so that messages and other timed parts of the HUD look as they do in play.
        const double end = double(options.atTick) * tick;
        for (double t = 0; t < end; t += 1 / 120.0) picture = game.frame(1000 + t);
        picture = game.frame(1000 + end);
    }

    MTLTextureDescriptor* d = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA16Float width:NSUInteger(panel.pixels.width)
                                                                                height:NSUInteger(panel.pixels.height) mipmapped:NO];
    d.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite;
    d.storageMode = MTLStorageModeShared;
    id<MTLTexture> target = [device newTextureWithDescriptor:d];
    Hud hud(device);
    const bhop::Overlay overlay = hud.build(picture.hud, settings, {}, drawable);
    renderer->draw(target, nil, viewOf(picture, settings, double(options.atTick) * 0.01), figureOf(picture), overlay, renderSettings(settings, 1, drawable),
                   [](const bhop::FrameStats&) {});
    renderer->waitIdle();
    const std::string& out = thumbnail ? options.thumbnail : options.screenshot;
    if (!savePicture(target, out, thumbnail ? 0.5 : 1)) fail("cannot save " + out);
    return 0;
}

}  // namespace strafe
