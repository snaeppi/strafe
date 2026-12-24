#import "shell/app_controller.h"

#import <IOKit/pwr_mgt/IOPMLib.h>

#include <algorithm>
#include <deque>
#include <filesystem>
#include <iterator>
#include <memory>

#include "audio/mixer.h"
#include "game/format.h"
#include "game/pacing.h"
#include "game/units.h"
#include "shell/app_name.h"
#include "shell/automation.h"
#import "shell/bridge.h"
#include "shell/capture.h"
#include "shell/displays.h"
#import "shell/game_view.h"
#include "shell/maps.h"
#include "shell/sound.h"
#include "shell/store.h"
#import "StrafeUI-Swift.h"

using namespace strafe;

namespace {

enum class Phase { Title, Loading, Playing, Paused, Finished, Watching, WatchPaused, Measuring };

NSString* ns(const std::string& s) { return [NSString stringWithUTF8String:s.c_str()] ?: @""; }

std::string supportFolder() {
    NSURL* base = [NSFileManager.defaultManager URLForDirectory:NSApplicationSupportDirectory inDomain:NSUserDomainMask appropriateForURL:nil create:YES error:nil];
    return std::string(base.path.UTF8String) + "/" + kAppName;
}

// Measurements and pictures must not read or change the player's own records.
std::string dataFolder(const Options& options, bool interactive) {
    if (!options.data.empty()) return options.data;
    return interactive ? supportFolder() : std::string(NSTemporaryDirectory().UTF8String) + kAppName + "-" + std::to_string(getpid());
}

std::string mapsFolder(const Options& options) {
    if (!options.maps.empty()) return options.maps;
    return std::string(NSBundle.mainBundle.resourcePath.UTF8String) + "/maps";
}

// What a map needs before it can be played, prepared away from the main and game threads.
struct Prepared {
    std::shared_ptr<const Course> course;  // null if the map cannot be read
    std::shared_ptr<const Track> track;    // null if no run was given or the map has changed since
    std::string error;
};

}  // namespace

@interface SFAppController () <SFActions>
@end

@implementation SFAppController {
    Options _options;
    std::unique_ptr<Store> _store;
    Settings _settings;
    Progress _progress;
    std::deque<MapEntry> _maps;  // grows at the end only, so pointers to entries stay valid
    NSCache<NSString*, NSImage*>* _pictures;

    audio::Mixer _mixer;
    std::unique_ptr<SoundOutput> _sound;
    std::unique_ptr<GameLoop> _loop;
    SFGameWindow* _window;
    SFGameView* _view;
    SFMenu* _menu;

    Phase _phase;
    const MapEntry* _map;            // the one that is loaded, null before the first
    std::shared_ptr<const Course> _course;
    bhop::PresetId _preset;          // of the current run
    int _loadCount;                  // tells a finished load from one that was replaced
    std::optional<bhop::Replay> _lastRun;
    SFResult* _result;
    std::vector<DisplayInfo> _displays;
    PictureTrial _picture;
    RateSwitch _rate;
    CGDirectDisplayID _shownOn;      // the display the window was on last
    CGDirectDisplayID _triedFrom;    // and the one before the picture that is being tried
    BOOL _toldAboutRhythm;
    StillWindow _still;
    id _activity;
    std::unique_ptr<Automation> _automation;
}

- (instancetype)initWithOptions:(Options)options {
    if (!(self = [super init])) return nil;
    _options = std::move(options);
    _phase = Phase::Title;
    _pictures = [NSCache new];
    return self;
}

// MARK: Starting and quitting

- (void)applicationDidFinishLaunching:(NSNotification*)notification {
    _store = std::make_unique<Store>(dataFolder(_options, [self interactive]));
    _settings = _store->loadSettings();
    _progress = _store->loadProgress();
    if (_options.windowed) _settings.set(Setting::Fullscreen, 0);
    if (![self interactive]) _settings.set(Setting::MasterVolume, 0);
    _picture = PictureTrial(_settings.picture());
    // Maps that the player added are kept with the records.
    std::vector<std::string> folders{mapsFolder(_options)};
    if (_options.maps.empty()) folders.push_back(dataFolder(_options, [self interactive]) + "/maps");
    std::ranges::move(findMaps(folders), std::back_inserter(_maps));

    useKeyboardLayoutNames();
    [self makeMenuBar];
    [self makeWindow];
    _sound = std::make_unique<SoundOutput>(_mixer);
    __weak SFAppController* weak = self;
    _loop = std::make_unique<GameLoop>(_view.metalLayer, _mixer, [weak](GameEvent e) { [weak handle:std::move(e)]; });
    _loop->setSettings(_settings);
    [_view updateDrawable];
    _loop->start();
    _sound->start();
    [self watchSystem];
    [NSTimer scheduledTimerWithTimeInterval:5 repeats:YES block:^(NSTimer*) { [weak keepWindowFresh:NO]; }];
    [NSApp activate];
    [self begin];

    if (const auto damaged = _store->takeRecovered(); !damaged.empty())
        [_menu say:[NSString stringWithFormat:@"%@ could not be read and was set aside. Everything else is still here.", ns(damaged.front())]];
}

- (void)begin {
    if (![self interactive]) return [self automate];
    if (!_options.replay.empty()) return [self watchFile:_options.replay];
    if (!_options.map.empty()) {
        if (const MapEntry* map = [self findMap:_options.map]) return [self play:*map];
        [_menu say:[NSString stringWithFormat:@"There is no map at %@.", ns(_options.map)]];
    }
    [self showTitle];
    if (!_options.menu.empty()) [_menu openPage:ns(_options.menu)];
}

- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication*)app { return YES; }
- (BOOL)applicationSupportsSecureRestorableState:(NSApplication*)app { return YES; }

- (void)applicationWillTerminate:(NSNotification*)notification {
    _view.captured = NO;
    _rate.giveBack();
    [self saveSettingsNow];
    // Closing the window sends more notifications, which must not reach a loop that is gone.
    _window.delegate = nil;
    [NSNotificationCenter.defaultCenter removeObserver:self];
    [NSWorkspace.sharedWorkspace.notificationCenter removeObserver:self];
    _phase = Phase::Title;
    if (_sound) _sound->stop();
    if (_loop)
        if (const auto attempt = _loop->stop()) _store->addAttempt(*attempt);
    _loop.reset();
}

- (void)makeMenuBar {
    NSString* name = @(kAppName);
    NSMenu* bar = [NSMenu new];
    NSMenu* app = [NSMenu new];
    [app addItemWithTitle:[@"About " stringByAppendingString:name] action:@selector(orderFrontStandardAboutPanel:) keyEquivalent:@""];
    [app addItem:NSMenuItem.separatorItem];
    [app addItemWithTitle:[@"Hide " stringByAppendingString:name] action:@selector(hide:) keyEquivalent:@"h"];
    [app addItemWithTitle:@"Hide Others" action:@selector(hideOtherApplications:) keyEquivalent:@"h"].keyEquivalentModifierMask = NSEventModifierFlagCommand | NSEventModifierFlagOption;
    [app addItem:NSMenuItem.separatorItem];
    [app addItemWithTitle:[@"Quit " stringByAppendingString:name] action:@selector(terminate:) keyEquivalent:@"q"];
    [bar addItemWithTitle:name action:nil keyEquivalent:@""].submenu = app;
    NSMenu* window = [[NSMenu alloc] initWithTitle:@"Window"];
    [window addItemWithTitle:@"Full Screen" action:@selector(toggleGameFullScreen:) keyEquivalent:@"f"].keyEquivalentModifierMask = NSEventModifierFlagCommand | NSEventModifierFlagControl;
    [window addItemWithTitle:@"Minimize" action:@selector(performMiniaturize:) keyEquivalent:@"m"];
    [bar addItemWithTitle:@"Window" action:nil keyEquivalent:@""].submenu = window;
    NSApp.mainMenu = bar;
}

// MARK: Window

- (void)makeWindow {
    _view = [[SFGameView alloc] initWithFrame:NSMakeRect(0, 0, 1512, 982)];
    _menu = [[SFMenu alloc] initWithActions:self];
    NSView* content = [[NSView alloc] initWithFrame:_view.frame];
    content.wantsLayer = YES;
    content.layer.backgroundColor = NSColor.blackColor.CGColor;
    for (NSView* v in @[ _view, _menu.view ]) {
        v.frame = content.bounds;
        v.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
        [content addSubview:v];
    }

    __weak SFAppController* weak = self;
    _view.onKey = [weak](NSEvent* e) { return [weak key:e] == YES; };
    _view.onButton = [weak](KeyCode code) { return [weak button:code] == YES; };
    _view.onInput = [weak](const InputEvent& e) {
        if (SFAppController* me = weak; me && me->_loop) me->_loop->input(e);
    };
    _view.onDrawableChange = [weak](const Drawable& d) {
        if (SFAppController* me = weak; me && me->_loop) me->_loop->setDrawable(d);
    };
    _view.onMouseLost = [weak] { [weak pause]; };
    _view.onHeadroom = [weak](float headroom) {
        if (SFAppController* me = weak; me && me->_loop) me->_loop->setHeadroom(headroom);
    };

    _window = [[SFGameWindow alloc] initWithContentRect:NSMakeRect(0, 0, 1280, 800) styleMask:NSWindowStyleMaskTitled backing:NSBackingStoreBuffered defer:NO];
    _window.title = @(kAppName);
    _window.appearance = [NSAppearance appearanceNamed:NSAppearanceNameDarkAqua];  // for the title bar in a window
    _window.contentView = content;
    _window.delegate = self;
    _window.releasedWhenClosed = NO;
    _window.opaque = YES;
    _window.backgroundColor = NSColor.blackColor;
    _window.acceptsMouseMovedEvents = YES;
    _window.contentMinSize = NSMakeSize(1100, 700);
    _window.tabbingMode = NSWindowTabbingModeDisallowed;
    const NSRect here = NSScreen.mainScreen.frame;  // the display the player started the game from
    [_window setFrameOrigin:NSMakePoint(NSMidX(here) - 640, NSMidY(here) - 400)];
    [self fitWindow];
    [_window makeFirstResponder:_view];
    [_window makeKeyAndOrderFront:nil];
}

// Full screen is a borderless window over the whole panel. The system's own full screen mode would
// leave out the rows beside the notch.
- (void)fitWindow {
    const bool full = _settings.on(Setting::Fullscreen);
    _displays = connectedDisplays();
    NSScreen* screen = _window.screen ?: NSScreen.mainScreen;
    if (const DisplayInfo* display = [self displayFor:_picture.used()]; full && display) screen = screenOf(display->id);
    _view.picture = _picture.used();
    if (full) {
        _window.styleMask = NSWindowStyleMaskBorderless;
        _window.collectionBehavior = NSWindowCollectionBehaviorFullScreenNone | NSWindowCollectionBehaviorManaged;
        [_window setFrame:screen.frame display:YES];
        _window.level = NSApp.active ? NSMainMenuWindowLevel + 1 : NSNormalWindowLevel;
    } else {
        _window.level = NSNormalWindowLevel;
        const bool was = _window.styleMask == NSWindowStyleMaskBorderless || !_window.visible;
        _window.styleMask = NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable;
        if (was) {
            const NSRect area = screen.visibleFrame;
            const CGFloat width = std::min<CGFloat>(1280, NSWidth(area) - 80), height = std::min<CGFloat>(800, NSHeight(area) - 60);
            [_window setFrame:[_window frameRectForContentRect:NSMakeRect(NSMidX(area) - width / 2, NSMidY(area) - height / 2, width, height)] display:YES];
        }
    }
    _window.hasShadow = !full;  // a shadow would keep the picture from going to the display directly
    [self switchRate];
    [self updatePresentation];
    [_window makeFirstResponder:_view];
    [_view updateDrawable];
    [self pauseIfMoved];
}

// The one that was chosen, or the one the window is on if that is not connected. Null in the short
// time in which there is none at all.
- (const DisplayInfo*)displayFor:(const PictureChoice&)choice {
    const DisplayInfo* here = _displays.empty() ? nullptr : &_displays.front();
    for (const DisplayInfo& d : _displays) {
        if (!choice.display.empty() && d.uuid == choice.display) return &d;
        if (screenOf(d.id) == (_window.screen ?: NSScreen.mainScreen)) here = &d;
    }
    return here;
}

// The desktop may run slower than the display can. A higher rate does not disturb other apps, so it
// stays while they are in front.
- (void)switchRate {
    if (!_settings.on(Setting::Fullscreen)) return _rate.giveBack();
    if (!NSApp.active) return;
    const DisplayInfo* display = [self displayFor:_picture.used()];
    if (!display) return;
    if (const RateChoice choice = chooseRate(display->modes, display->current, _picture.used().rate); choice.mode) _rate.use(*display, *choice.mode);
}

// Without the display it was on, the game goes on somewhere else, but not in the middle of a run.
- (void)pauseIfMoved {
    const DisplayInfo* now = nullptr;
    for (const DisplayInfo& d : _displays)
        if (screenOf(d.id) == _window.screen) now = &d;
    if (!now || now->id == _shownOn) return;
    _shownOn = now->id;
    [self pause];
}

- (void)updatePresentation {
    const bool cover = _settings.on(Setting::Fullscreen) && NSApp.active;
    NSApp.presentationOptions = cover ? NSApplicationPresentationHideDock | NSApplicationPresentationHideMenuBar : NSApplicationPresentationDefault;
}

- (void)toggleGameFullScreen:(id)sender {
    [self setValue:_settings.on(Setting::Fullscreen) ? 0 : 1 of:NSInteger(Setting::Fullscreen)];
}

- (void)watchSystem {
    NSNotificationCenter* app = NSNotificationCenter.defaultCenter;
    [app addObserver:self selector:@selector(screensChanged) name:NSApplicationDidChangeScreenParametersNotification object:nil];
    NSNotificationCenter* workspace = NSWorkspace.sharedWorkspace.notificationCenter;
    [workspace addObserver:self selector:@selector(screensSlept) name:NSWorkspaceScreensDidSleepNotification object:nil];
    [workspace addObserver:self selector:@selector(screensWoke) name:NSWorkspaceScreensDidWakeNotification object:nil];
    [workspace addObserver:self selector:@selector(screensSlept) name:NSWorkspaceSessionDidResignActiveNotification object:nil];
    [workspace addObserver:self selector:@selector(screensWoke) name:NSWorkspaceSessionDidBecomeActiveNotification object:nil];
}

- (void)screensChanged {
    [self fitWindow];
    [_menu refresh];  // the video settings offer what is connected now
}
- (void)screensSlept {
    [self pause];
    _loop->setSuspended(true);
}
- (void)screensWoke {
    _loop->setSuspended(false);
    [self fitWindow];
}
- (void)windowDidChangeOcclusionState:(NSNotification*)n {
    if (!_loop) return;
    const bool visible = _window.occlusionState & NSWindowOcclusionStateVisible;
    if (!visible) [self pause];
    _loop->setSuspended(!visible);
}
- (void)windowDidResignKey:(NSNotification*)n { [self pause]; }
- (void)applicationDidResignActive:(NSNotification*)n {
    [self pause];
    if (_settings.on(Setting::Fullscreen)) _window.level = NSNormalWindowLevel;
    if (_rate.isSlower()) _rate.giveBack();
    [self updatePresentation];
}
- (void)applicationDidBecomeActive:(NSNotification*)n {
    if (_window) [self fitWindow];
}
- (void)windowDidChangeScreen:(NSNotification*)n {
    [_view updateDrawable];
    [self pauseIfMoved];
}
- (void)windowWillClose:(NSNotification*)n { [NSApp terminate:nil]; }

// The display must not dim during a run that uses only the mouse wheel and a few keys.
- (void)holdAwake:(BOOL)hold {
    if (hold && !_activity)
        _activity = [NSProcessInfo.processInfo beginActivityWithOptions:NSActivityUserInitiated | NSActivityLatencyCritical | NSActivityIdleDisplaySleepDisabled reason:@"Playing"];
    if (!hold && _activity) {
        [NSProcessInfo.processInfo endActivity:_activity];
        _activity = nil;
    }
}

// See StillWindow. The background is behind the picture, and black in either colour space. Any other
// colour, even there, makes macOS take the slow way.
- (void)keepWindowFresh:(BOOL)putBack {
    if ([self inMenu] || !_still.wantsChange(CACurrentMediaTime(), putBack)) return;
    NSView* behind = _view.superview;
    const bool gray = CGColorGetNumberOfComponents(behind.layer.backgroundColor) == 2;
    CGColorRef black = gray ? CGColorCreateGenericRGB(0, 0, 0, 1) : CGColorCreateGenericGray(0, 1);
    behind.layer.backgroundColor = black;
    CGColorRelease(black);
}

// MARK: Input that is not for the game

- (BOOL)inMenu { return _phase != Phase::Playing && _phase != Phase::Watching && _phase != Phase::Measuring; }

- (BOOL)key:(NSEvent*)event {
    constexpr unsigned short kEscape = 0x35, kReturn = 0x24, kTab = 0x30;
    if (event.modifierFlags & NSEventModifierFlagCommand) {
        if (event.keyCode == kTab) [NSApp hide:nil];  // the app switcher is off while the mouse is captured
        return NO;
    }
    if (_phase == Phase::Measuring) return YES;
    if ([self inMenu]) {
        if (_phase == Phase::Loading) return YES;
        if (event.isARepeat && _menu.isListening) return YES;
        [NSCursor setHiddenUntilMouseMoves:YES];
        (void)[_menu handleKey:event.keyCode characters:event.charactersIgnoringModifiers ?: @""];
        return YES;
    }
    if (event.keyCode == kEscape) {
        [self pause];
        return YES;
    }
    if (event.keyCode == kReturn && _phase == Phase::Playing) _loop->post([](Game& g) { g.skipHints(); });
    return NO;
}

- (BOOL)button:(KeyCode)code {
    if ([self inMenu]) return [_menu capture:code];
    if (_phase != Phase::Watching || code != kMouseButtonBase) return NO;
    [self pause];
    return YES;
}

// MARK: Maps

- (const MapEntry*)findMap:(const std::string&)nameOrPath {
    for (const MapEntry& m : _maps)
        if (m.name == nameOrPath) return &m;
    std::error_code ignored;
    std::filesystem::path path(nameOrPath);
    if (std::filesystem::is_directory(path, ignored)) path /= "map.bmap";
    const std::string absolute = std::filesystem::weakly_canonical(path, ignored).string();
    for (const MapEntry& m : _maps)
        if (std::filesystem::weakly_canonical(m.path, ignored).string() == absolute) return &m;
    if (!std::filesystem::exists(absolute, ignored)) return nullptr;
    std::optional<MapEntry> extra = readMap(absolute);
    if (!extra) return nullptr;
    return &_maps.emplace_back(std::move(*extra));
}

- (const MapEntry*)titleMap {
    const MapEntry* first = nullptr;
    for (const MapEntry& m : _maps) {
        if (m.broken) continue;
        if (m.name == _progress.lastMap) return &m;
        if (!first) first = &m;
    }
    return first;
}

// Reads a map, unless it is the one that is loaded, and plays `replay` through it. Then calls `ready`
// on the main thread, unless something else was started in the meantime.
- (void)prepare:(const MapEntry&)map replay:(std::optional<bhop::Replay>)replay then:(std::function<void(Prepared)>)ready {
    const int count = ++_loadCount;
    const std::string path = map.path;
    const StageNames stages = map.stages;
    const std::shared_ptr<const Course> known = _course && _course->path == path ? _course : nullptr;
    __weak SFAppController* weak = self;
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
      Prepared prepared;
      prepared.course = known ? known : loadCourse(path, prepared.error, stages);
      if (prepared.course && replay) prepared.track = retrace(prepared.course->world, *replay);
      dispatch_async(dispatch_get_main_queue(), ^{
        if (SFAppController* me = weak; me && count == me->_loadCount) ready(prepared);
      });
    });
}

- (void)showLoading:(const MapEntry&)map {
    if (_course && _course->path == map.path) return;
    _phase = Phase::Loading;
    _view.captured = NO;
    [_menu show:SFRootLoading map:ns(map.name) progress:@"" result:nil];
}

// Hands a prepared map to the renderer, then calls `ready` on the main thread.
- (void)enter:(const MapEntry&)map with:(const Prepared&)prepared then:(std::function<void()>)ready {
    if (!prepared.course) return [self loadFailed:map why:prepared.error];
    const int count = _loadCount;
    const MapEntry* entry = &map;
    const std::shared_ptr<const Course> course = prepared.course;
    __weak SFAppController* weak = self;
    _loop->loadMap(map.path, [=](Game&) {
        dispatch_async(dispatch_get_main_queue(), ^{
          SFAppController* me = weak;
          if (!me || count != me->_loadCount) return;
          me->_map = entry;
          me->_course = course;
          ready();
        });
    }, [=](std::string why) {
        if (SFAppController* me = weak; me && count == me->_loadCount) [me loadFailed:*entry why:why];
    });
}

- (void)load:(const MapEntry&)map replay:(std::optional<bhop::Replay>)replay then:(std::function<void(Prepared)>)ready {
    [self showLoading:map];
    const MapEntry* entry = &map;
    [self prepare:map replay:std::move(replay) then:[self, entry, ready](Prepared p) {
        [self enter:*entry with:p then:[p, ready] { ready(p); }];
    }];
}

// With the run to beat.
- (void)load:(const MapEntry&)map preset:(bhop::PresetId)preset then:(std::function<void(std::shared_ptr<const Course>, BestRun)>)ready {
    const std::optional<Record> record = _store->record(map.name, preset);
    std::optional<bhop::Replay> replay = _store->bestReplay(map.name, preset);
    const uint32_t ticks = record ? record->ticks : 0;
    if (replay && replay->ticks != ticks) replay.reset();  // of an earlier best, the last one could not be saved
    [self load:map replay:std::move(replay) then:[ticks, ready](Prepared p) { ready(p.course, {ticks, p.track}); }];
}

- (void)loadFailed:(const MapEntry&)map why:(const std::string&)why {
    NSLog(@"Loading failed: %s", why.c_str());
    if (![self interactive] && _options.press.empty()) {
        fprintf(stderr, "%s\n", why.c_str());
        exit(1);
    }
    for (MapEntry& m : _maps) m.broken |= &m == &map;
    _map = nullptr;
    _course = nullptr;
    [self showTitle];
    [_menu say:[NSString stringWithFormat:@"%@ could not be loaded.", ns(map.title)]];
}

- (BOOL)interactive { return _options.benchmark.empty() && _options.soakMinutes == 0 && _options.screenshot.empty() && _options.press.empty(); }

// MARK: Situations

- (void)showTitle {
    const MapEntry* map = [self titleMap];
    [self holdAwake:NO];
    if (!map) {
        _phase = Phase::Title;
        [_menu show:SFRootTitle map:nil progress:@"" result:nil];
        return;
    }
    std::optional<bhop::Replay> route = map->route.empty() ? std::nullopt : bhop::loadReplay(map->route);
    if (!route) route = _store->bestReplay(map->name, _settings.movementFor(map->preset));
    [self load:*map replay:std::move(route) then:[self, map](Prepared p) {
        self->_phase = Phase::Title;
        self->_loop->post([p](Game& g) { g.showTitle(p.course, p.track); });
        self->_loop->setIdle(false);
        [self->_menu show:SFRootTitle map:ns(map->name) progress:@"" result:nil];
    }];
}

- (void)play:(const MapEntry&)map {
    const bhop::PresetId preset = _settings.movementFor(map.preset);
    const std::string name = map.name;
    const bool hints = map.training && _settings.on(Setting::Hints) && !_progress.hintsDone;
    [self load:map preset:preset then:[self, preset, name, hints](std::shared_ptr<const Course> course, BestRun best) {
        self->_preset = preset;
        self->_loop->post([=](Game& g) { g.play(course, preset, best, hints); });
        if (self->_progress.lastMap != name) {
            self->_progress.lastMap = name;
            self->_store->saveProgress(self->_progress);
        }
        [self takeOver:Phase::Playing];
    }];
}

- (void)watch:(const MapEntry&)map replay:(bhop::Replay)replay title:(std::string)title {
    // A recording that never reached the finish has no time.
    if (replay.ticks > 0) title += ", " + formatTime(float(replay.ticks) * bhop::preset(replay.preset).tick, 3);
    const MapEntry* entry = &map;
    [self prepare:map replay:std::move(replay) then:[self, entry, title](Prepared p) {
        if (p.course && !p.track) {
            if (!self->_course) [self showTitle];  // the app was started with this replay
            return [self->_menu say:@"The map has changed since this run was recorded, so it can no longer be shown."];
        }
        [self showLoading:*entry];
        [self enter:*entry with:p then:[self, p, title] {
            self->_loop->post([p, title](Game& g) { g.watch(p.course, p.track, title); });
            [self takeOver:Phase::Watching];
        }];
    }];
}

- (void)watchFile:(const std::string&)path {
    const std::optional<bhop::Replay> replay = bhop::loadReplay(path);
    const MapEntry* map = replay ? [self findMap:replay->map] : nullptr;
    if (map) return [self watch:*map replay:*replay title:map->title];
    [self showTitle];
    [_menu say:replay ? [NSString stringWithFormat:@"This replay needs the map %@, which is not here.", ns(replay->map)] : @"That file is not a replay this version can read."];
}

// Hands mouse and keyboard to the game.
- (void)takeOver:(Phase)phase {
    ++_loadCount;  // whatever is still being prepared is no longer wanted
    _phase = phase;
    [_menu hide];
    _loop->setIdle(false);
    [self holdAwake:YES];
    if (!NSApp.active && [self interactive]) return [self pause];
    _view.captured = [self interactive] || !_options.press.empty();
    [_view pressHeldKeys:_settings.bindings];
}

- (void)pause {
    if (_phase != Phase::Playing && _phase != Phase::Watching) return;
    const bool watching = _phase == Phase::Watching;
    _phase = watching ? Phase::WatchPaused : Phase::Paused;
    _view.captured = NO;
    [self holdAwake:NO];
    _loop->post([](Game& g) { g.setPaused(true); });
    _loop->setIdle(true);
    [_menu show:watching ? SFRootReplayPause : SFRootPause map:_map ? ns(_map->name) : nil progress:[self runLine:watching] result:nil];
    if (_loop->refreshesPerFrame() > 1 && !std::exchange(_toldAboutRhythm, YES)) [_menu say:[self rhythmText]];
    [self saveSettingsNow];
}

- (NSString*)runLine:(BOOL)watching {
    if (!_map) return @"";
    return watching ? ns(_map->title) : [NSString stringWithFormat:@"%@, %s", ns(_map->title), presetName(_preset)];
}

- (void)handle:(GameEvent)event {
    if (_automation) _automation->handle(event);
    if (std::holds_alternative<PutBack>(event)) [self keepWindowFresh:YES];
    if (_phase == Phase::Measuring) return;
    if (const auto* run = std::get_if<RunFinished>(&event)) [self finished:*run];
    if (const auto* ended = std::get_if<AttemptEnded>(&event)) _store->addAttempt(ended->replay);
    if (std::holds_alternative<FinishShown>(event) && _phase == Phase::Playing && _result) {
        _phase = Phase::Finished;
        _view.captured = NO;
        [self holdAwake:NO];
        _loop->post([](Game& g) { g.setPaused(true); });
        _loop->setIdle(true);
        [_menu show:SFRootFinish map:_map ? ns(_map->name) : nil progress:@"" result:_result];
    }
    if (std::holds_alternative<HintsFinished>(event)) {
        _progress.hintsDone = true;
        _store->saveProgress(_progress);
    }
}

- (void)finished:(const RunFinished&)run {
    if (run.practice || !_map) return;
    const bool best = _store->addFinish(run.replay);
    _lastRun = run.replay;
    _result = [self resultFor:*_map seconds:run.seconds difference:run.difference isBest:best];
    if (const auto saved = _store->record(run.replay.map, run.replay.preset); best && (!saved || saved->ticks != run.replay.ticks))
        [_menu say:@"This time could not be saved. Is there space left on the disk?"];
    if (!best) return;
    // Race the new best from the next start on.
    const std::shared_ptr<const Course> course = _course;
    const bhop::Replay replay = run.replay;
    __weak SFAppController* weak = self;
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
      const BestRun next{replay.ticks, retrace(course->world, replay)};
      dispatch_async(dispatch_get_main_queue(), ^{
        SFAppController* me = weak;
        if (me && me->_course == course) me->_loop->post([next](Game& g) { g.setBest(next); });
      });
    });
}

- (SFResult*)resultFor:(const MapEntry&)map seconds:(float)seconds difference:(std::optional<float>)difference isBest:(bool)isBest {
    SFResult* r = [SFResult new];
    r.mapTitle = ns(map.title);
    r.movement = @(presetName(_preset));
    r.time = ns(formatTime(seconds, 3));
    if (difference) r.difference = ns(formatDifference(*difference, 3));
    r.pace = !difference || std::abs(*difference) < 1e-6f ? SFPaceEqual : *difference < 0 ? SFPaceAhead : SFPaceBehind;
    r.isBest = isBest;
    if (const auto record = _store->record(map.name, _preset)) r.best = ns(formatTime(record->seconds(), 3));
    if (const MapEntry* next = [self mapAfter:map]) r.nextMapTitle = ns(next->title);
    return r;
}

- (const MapEntry*)mapAfter:(const MapEntry&)map {
    const size_t count = _maps.size();
    size_t at = 0;
    while (at < count && _maps[at].name != map.name) ++at;
    for (size_t i = 1; i < count; ++i)
        if (const MapEntry& next = _maps[(at + i) % count]; !next.broken) return &next;
    return nullptr;
}

// MARK: SFActions

- (NSString*)appName { return @(kAppName); }
- (NSInteger)maximumKeys { return NSInteger(Bindings::kMaxKeys); }

- (NSArray<SFMap*>*)maps {
    NSDateFormatter* dates = [NSDateFormatter new];
    dates.locale = [NSLocale localeWithLocaleIdentifier:@"en_GB"];
    dates.dateFormat = @"d MMMM yyyy";
    NSMutableArray* out = [NSMutableArray new];
    for (const MapEntry& m : _maps) {
        if (m.broken) continue;
        const bhop::PresetId preset = _settings.movementFor(m.preset);
        SFMap* map = [SFMap new];
        map.name = ns(m.name);
        map.title = ns(m.title);
        map.detail = ns(m.description);
        map.movement = @(presetName(preset));
        map.stages = ns(m.stages.summary(m.stageCount));
        map.community = m.community;
        map.credits = ns(m.credits);
        map.tier = m.tier;
        map.training = m.training;
        map.hasRoute = !m.route.empty();
        map.thumbnail = [self picture:m.thumbnail];
        if (const auto record = _store->record(m.name, preset)) {
            map.best = ns(formatTime(record->seconds(), 3));
            map.finishes = record->finishes;
            if (record->date > 0) map.bestDate = [dates stringFromDate:[NSDate dateWithTimeIntervalSince1970:record->date]];
            map.hasReplay = std::filesystem::exists(_store->replayPath(m.name, preset));
        }
        [out addObject:map];
    }
    return out;
}

- (NSImage*)picture:(const std::string&)path {
    if (path.empty()) return nil;
    NSImage* image = [_pictures objectForKey:ns(path)];
    if (!image && (image = [[NSImage alloc] initWithContentsOfFile:ns(path)])) [_pictures setObject:image forKey:ns(path)];
    return image;
}

- (NSArray<SFSetting*>*)settings {
    NSMutableArray* out = [NSMutableArray new];
    for (const SettingInfo& i : settingInfos()) {
        if (![self applies:i.setting]) continue;
        SFSetting* s = [SFSetting new];
        s.identifier = NSInteger(i.setting);
        s.page = SFSettingPage(i.page);
        s.kind = i.kind == SettingKind::Offer ? SFSettingKindChoice : SFSettingKind(i.kind);
        s.key = @(i.id);
        s.label = @(i.label);
        s.help = @(i.help);
        s.minimum = i.min, s.maximum = i.max, s.step = i.step, s.initial = i.initial;
        NSMutableArray* choices = [NSMutableArray new];
        for (const char* c : i.choices) [choices addObject:@(c)];
        for (const std::string& c : [self offersFor:i.setting]) [choices addObject:ns(c)];
        s.choices = choices;
        [out addObject:s];
    }
    return out;
}

- (NSArray<SFBinding*>*)bindings {
    NSMutableArray* out = [NSMutableArray new];
    for (const ActionInfo& a : actions()) {
        SFBinding* b = [SFBinding new];
        b.action = NSInteger(a.action);
        b.label = @(a.label);
        NSMutableArray *names = [NSMutableArray new], *codes = [NSMutableArray new];
        for (const KeyCode key : _settings.bindings.keys(a.action)) {
            [names addObject:ns(keyName(key))];
            [codes addObject:@(key)];
        }
        b.keyNames = names;
        b.keyCodes = codes;
        [out addObject:b];
    }
    return out;
}

// MARK: The picture

// What can be chosen depends on the display that is chosen.
- (std::vector<PixelSize>)sizes {
    const DisplayInfo* display = [self displayFor:_picture.shown()];
    return pictureSizes(display ? display->panel : PanelShape{{1, 1}}, _picture.shown().aspect, _picture.shown().stretched);
}
- (std::vector<double>)rates {
    const DisplayInfo* display = [self displayFor:_picture.shown()];
    return display ? refreshRates(display->modes, display->current) : std::vector<double>{60};
}

- (BOOL)applies:(Setting)setting {
    const bool full = _settings.on(Setting::Fullscreen);
    switch (setting) {
        case Setting::Display: return full && _displays.size() > 1;
        case Setting::AspectRatio:
        case Setting::Resolution: return full;
        case Setting::Scaling: return full && _picture.shown().aspect != Aspect::Display;
        case Setting::RefreshRate: return full && [self rates].size() > 1;
        default: return YES;
    }
}

- (std::vector<std::string>)offersFor:(Setting)setting {
    std::vector<std::string> offers;
    if (setting == Setting::Display) {
        offers.push_back("Automatic");
        for (const DisplayInfo& d : _displays) offers.push_back(d.name);
    }
    if (setting == Setting::Resolution)
        for (const PixelSize size : [self sizes]) offers.push_back(sizeText(size));
    if (setting == Setting::RefreshRate)
        for (const double rate : [self rates]) offers.push_back(rateText(rate));
    return offers;
}

- (float)valueOf:(NSInteger)setting {
    const PictureChoice& p = _picture.shown();
    switch (Setting(setting)) {
        case Setting::Display: {
            const auto chosen = std::ranges::find(_displays, p.display, &DisplayInfo::uuid);
            return chosen == _displays.end() ? 0 : float(chosen - _displays.begin() + 1);
        }
        case Setting::AspectRatio: return float(p.aspect);
        case Setting::Scaling: return p.stretched;
        case Setting::Resolution: return float(nearestSize([self sizes], p.height));
        case Setting::RefreshRate: return float(nearestRate([self rates], p.rate));
        default: return _settings[Setting(setting)];
    }
}

// False if the setting has nothing to do with the picture's size, shape, rate or place.
- (BOOL)choosePicture:(Setting)setting index:(size_t)index {
    PictureChoice p = _picture.shown();
    if (const size_t offers = [self offersFor:setting].size(); offers > 0) index = std::min(index, offers - 1);  // a display may just have gone
    switch (setting) {
        case Setting::Display: p.display = index == 0 ? "" : _displays.at(index - 1).uuid; break;
        case Setting::AspectRatio: p.aspect = Aspect(index); break;
        case Setting::Scaling: p.stretched = index != 0; break;
        case Setting::Resolution: p.height = index == 0 ? 0 : float([self sizes].at(index).height); break;
        case Setting::RefreshRate: p.rate = index == 0 ? 0 : float([self rates].at(index)); break;
        default: return NO;
    }
    _picture.edit(p);
    return YES;
}

- (BOOL)pictureChanged { return _picture.edited() && _settings.on(Setting::Fullscreen); }

- (NSString*)pictureText {
    const Drawable& d = _view.drawable;
    return ns(sizeText(d.picture.size) + ", " + rateText(d.frameRate));
}

- (void)applyPicture {
    _triedFrom = _shownOn;
    _picture.use();
    [self fitWindow];
}

- (void)keepPicture:(BOOL)keep {
    if (keep) {
        _picture.keep();
        _settings.setPicture(_picture.kept());
        return [self settingsChanged];
    }
    _picture.goBack();
    // "Automatic" means the display the window is on, and the player may see nothing on this one.
    if (NSScreen* before = screenOf(_triedFrom); before && _settings.on(Setting::Fullscreen)) [_window setFrameOrigin:before.frame.origin];
    [self fitWindow];
}

- (void)setValue:(float)value of:(NSInteger)setting {
    if ([self choosePicture:Setting(setting) index:size_t(value)]) return;
    _settings.set(Setting(setting), value);
    if (Setting(setting) == Setting::Hints && value > 0) _progress.hintsDone = false, _store->saveProgress(_progress);
    [self settingsChanged];
    if (Setting(setting) == Setting::Fullscreen) [self fitWindow];
}

- (void)resetSettingsOnPage:(SFSettingPage)page {
    for (const SettingInfo& i : settingInfos())
        if (SFSettingPage(i.page) == page) _settings.set(i.setting, i.initial);
    if (page == SFSettingPageControls) _settings.bindings = Bindings::defaults();
    if (page == SFSettingPageVideo) {
        _settings.display.clear();
        _picture = PictureTrial();
        [self fitWindow];
    }
    [self settingsChanged];
}

- (NSString*)noteForSetting:(NSInteger)setting {
    switch (Setting(setting)) {
        case Setting::Sensitivity:
            return [NSString stringWithFormat:@"A full turn takes %.1f cm at 800 dpi.", double(centimetresPerTurn(_settings[Setting::Sensitivity], 800))];
        case Setting::FieldOfView: {
            const PixelSize size = _view.drawable.picture.size;
            return [NSString stringWithFormat:@"In this picture that is %.0f degrees across.", double(horizontalFov(_settings[Setting::FieldOfView], float(size.width) / float(size.height)))];
        }
        case Setting::Fullscreen: return _settings.on(Setting::Fullscreen) ? nil : @"Resolution and refresh rate can only be chosen in full screen.";
        case Setting::Hdr: {
            const DisplayInfo* display = [self displayFor:_picture.used()];
            return !display || display->hdr ? nil : @"This display cannot show it.";
        }
        case Setting::Resolution:
            return _loop->refreshesPerFrame() > 1 ? [self rhythmText] : nil;
        case Setting::RefreshRate: {
            const std::optional<double> desktop = _rate.desktopRate();
            return desktop ? [NSString stringWithFormat:@"The desktop runs at %s. The game switches the display while it is open.", rateText(*desktop).c_str()] : nil;
        }
        default: return nil;
    }
}

- (NSString*)rhythmText {
    const double rate = _view.drawable.frameRate;
    return [NSString stringWithFormat:@"This picture is too large to be drawn %.0f times a second, so it runs at %.0f. A lower resolution is smoother.", rate,
                                      rate / _loop->refreshesPerFrame()];
}

- (NSString*)bindKey:(NSInteger)code replacing:(NSInteger)oldCode toAction:(NSInteger)action {
    if (oldCode >= 0 && oldCode != code) _settings.bindings.unbind(Action(action), KeyCode(oldCode));
    const std::optional<Action> loser = _settings.bindings.bind(Action(action), KeyCode(code));
    [self settingsChanged];
    return loser ? @(actions()[size_t(*loser)].label) : nil;
}

- (void)unbindKey:(NSInteger)code fromAction:(NSInteger)action {
    _settings.bindings.unbind(Action(action), KeyCode(code));
    [self settingsChanged];
}

- (void)settingsChanged {
    _loop->setSettings(_settings);
    [NSObject cancelPreviousPerformRequestsWithTarget:self selector:@selector(saveSettingsNow) object:nil];
    [self performSelector:@selector(saveSettingsNow) withObject:nil afterDelay:0.5];
}

- (void)saveSettingsNow {
    [NSObject cancelPreviousPerformRequestsWithTarget:self selector:@selector(saveSettingsNow) object:nil];
    if ([self interactive] && !_options.windowed && !_store->saveSettings(_settings)) NSLog(@"Settings could not be saved");
}

- (void)playSound:(SFSound)sound {
    switch (sound) {
        case SFSoundMove: return _mixer.play(audio::Cue::MenuMove);
        case SFSoundSelect: return _mixer.play(audio::Cue::MenuSelect);
        case SFSoundBack: return _mixer.play(audio::Cue::MenuBack);
        case SFSoundAdjust: return _mixer.play(audio::Cue::MenuAdjust, 0.5f);
    }
}

- (void)playMap:(NSString*)name {
    if (const MapEntry* map = [self findMap:name.UTF8String]) [self play:*map];
}
- (void)watchBestOnMap:(NSString*)name {
    const MapEntry* map = [self findMap:name.UTF8String];
    if (!map) return;
    const bhop::PresetId preset = _settings.movementFor(map->preset);
    if (const auto replay = _store->bestReplay(map->name, preset)) return [self watch:*map replay:*replay title:"Your best"];
    [_menu refresh];
    [_menu say:@"That replay could not be read and was set aside. Your time is still there."];
}
- (void)watchRouteOnMap:(NSString*)name {
    const MapEntry* map = [self findMap:name.UTF8String];
    if (const auto replay = map ? bhop::loadReplay(map->route) : std::nullopt) [self watch:*map replay:*replay title:"Clean run"];
}
- (void)watchLastRun {
    if (_lastRun && _map) [self watch:*_map replay:*_lastRun title:"Your run"];
}
- (void)playNextMap {
    if (const MapEntry* next = _map ? [self mapAfter:*_map] : nullptr) [self play:*next];
}

- (void)resume {
    if (_phase == Phase::Paused && _map && _settings.movementFor(_map->preset) != _preset) return [self play:*_map];  // new rules, new run
    const bool watching = _phase == Phase::WatchPaused;
    if (_phase != Phase::Paused && !watching) return;
    _loop->post([](Game& g) { g.setPaused(false); });
    [self takeOver:watching ? Phase::Watching : Phase::Playing];
}

- (void)restart {
    if (_phase == Phase::WatchPaused) {
        _loop->post([](Game& g) { g.restart(), g.setPaused(false); });
        return [self takeOver:Phase::Watching];
    }
    if (!_map) return;
    if (_settings.movementFor(_map->preset) != _preset) return [self play:*_map];
    _loop->post([](Game& g) { g.restart(), g.setPaused(false); });
    [self takeOver:Phase::Playing];
}

- (void)leaveToTitle { [self showTitle]; }
- (void)quit { [NSApp terminate:nil]; }

// MARK: Automation

- (void)automate {
    Automation::Stage stage;
    stage.options = &_options;
    stage.maps = &_maps;
    stage.window = _window;
    stage.view = _view;
    stage.loop = _loop.get();
    __weak SFAppController* weak = self;
    stage.find = [weak](const std::string& name) { return [weak findMap:name]; };
    stage.playScript = [weak](const MapEntry& map, bhop::Replay script, std::function<void()> started) {
        SFAppController* me = weak;
        [me load:map preset:script.preset then:[weak, script = std::move(script), started](std::shared_ptr<const Course> course, BestRun best) {
            SFAppController* again = weak;
            again->_loop->post([=](Game& g) { g.playScript(course, script, best); });
            again->_loop->setIdle(false);
            [again holdAwake:YES];
            again->_phase = Phase::Measuring;
            [again->_menu hide];
            started();
        }];
    };
    stage.showMenu = [weak](const std::string& screen, std::function<void()> shown) { [weak showForPicture:screen then:std::move(shown)]; };
    stage.play = [weak](const MapEntry& map, std::function<void()> started) {
        SFAppController* me = weak;
        [me play:map];
        [me when:Phase::Playing do:^{ started(); }];
    };
    _automation = std::make_unique<Automation>(std::move(stage));
    _automation->run();
}

// Brings up a screen as the player would see it.
- (void)showForPicture:(const std::string&)name then:(std::function<void()>)shown {
    const std::string screen = name;
    const MapEntry* map = _options.map.empty() ? [self titleMap] : [self findMap:_options.map];
    if (!map) {
        [self showTitle];
        [_menu openPage:ns(screen)];
        return shown();
    }
    if (screen != "pause" && screen != "finish" && screen != "replay") {
        _progress.lastMap = map->name;
        [self showTitle];
        return [self when:Phase::Title do:^{
          [self->_menu openPage:ns(screen)];
          shown();
        }];
    }
    if (screen == "replay") [self watchRouteOnMap:ns(map->name)];
    else [self play:*map];
    [self when:screen == "replay" ? Phase::Watching : Phase::Playing do:^{
      if (screen == "pause") [self pause];
      if (screen == "finish") {
          self->_result = [self resultFor:*map seconds:61.35f difference:-0.415f isBest:true];
          [self handle:FinishShown{}];
      }
      shown();
    }];
}

- (void)when:(Phase)phase do:(void (^)(void))work {
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, int64_t(0.1 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
      if (self->_phase == phase) work();
      else [self when:phase do:work];
    });
}

@end
