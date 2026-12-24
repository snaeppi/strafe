#import "shell/game_view.h"

#import <Carbon/Carbon.h>
#import <GameController/GameController.h>

#include <atomic>
#include <cmath>

#include "shell/displays.h"

using strafe::InputEvent;
using strafe::KeyCode;

namespace {

constexpr CFTimeInterval kRawMouseHolds = 0.1;  // how long after a raw event window events are ignored
constexpr CGFloat kTrackpadNotch = 24;          // points of smooth scrolling that count as one wheel notch

}  // namespace

namespace strafe {

void useKeyboardLayoutNames() {
    TISInputSourceRef source = TISCopyCurrentKeyboardLayoutInputSource();
    if (const auto data = (CFDataRef)TISGetInputSourceProperty(source, kTISPropertyUnicodeKeyLayoutData)) {
        const auto layout = reinterpret_cast<const UCKeyboardLayout*>(CFDataGetBytePtr(data));
        for (KeyCode key = 0; key <= kVK_ANSI_Grave; ++key) {
            if (key == kVK_Return || key == kVK_Tab || key == kVK_Space) continue;
            UInt32 dead = 0;
            UniChar text[4];
            UniCharCount length = 0;
            if (UCKeyTranslate(layout, key, kUCKeyActionDisplay, 0, LMGetKbdType(), kUCKeyTranslateNoDeadKeysMask, &dead, 4, &length, text) == noErr && length > 0 && text[0] > ' ')
                setKeyName(key, [NSString stringWithCharacters:text length:length].localizedUppercaseString.UTF8String);
        }
    }
    CFRelease(source);
}

}  // namespace strafe

@implementation SFGameWindow
- (BOOL)canBecomeKeyWindow { return YES; }
- (BOOL)canBecomeMainWindow { return YES; }
@end

@implementation SFGameView {
    CADisplayLink* _headroomLink;
    std::atomic<double> _lastRaw;
    std::atomic<bool> _capturedNow;
    dispatch_queue_t _mouseQueue;
    NSUInteger _modifiers;
    CGFloat _scrolled;
    void* _hotKeys;
}

- (instancetype)initWithFrame:(NSRect)frame {
    if (!(self = [super initWithFrame:frame])) return nil;
    _metalLayer = [CAMetalLayer layer];
    _metalLayer.device = MTLCreateSystemDefaultDevice();
    _metalLayer.pixelFormat = MTLPixelFormatRGBA16Float;
    _metalLayer.wantsExtendedDynamicRangeContent = YES;
    CGColorSpaceRef space = CGColorSpaceCreateWithName(kCGColorSpaceExtendedLinearDisplayP3);
    _metalLayer.colorspace = space;
    CGColorSpaceRelease(space);
    _metalLayer.opaque = YES;
    _metalLayer.framebufferOnly = YES;
    _metalLayer.maximumDrawableCount = 3;
    self.layer = _metalLayer;
    self.wantsLayer = YES;

    _mouseQueue = dispatch_queue_create("strafe.mouse", dispatch_queue_attr_make_with_qos_class(DISPATCH_QUEUE_SERIAL, QOS_CLASS_USER_INTERACTIVE, 0));
    for (GCMouse* mouse in GCMouse.mice) [self attachMouse:mouse];
    [NSNotificationCenter.defaultCenter addObserverForName:GCMouseDidConnectNotification object:nil queue:NSOperationQueue.mainQueue
                                                usingBlock:^(NSNotification* n) { [self attachMouse:n.object]; }];
    [NSNotificationCenter.defaultCenter addObserverForName:GCMouseDidDisconnectNotification object:nil queue:NSOperationQueue.mainQueue
                                                usingBlock:^(NSNotification*) { self->_onMouseLost(); }];
    NSEvent.mouseCoalescingEnabled = NO;
    // The application object swallows key releases while Command is held, which would leave keys stuck.
    __weak SFGameView* weak = self;
    [NSEvent addLocalMonitorForEventsMatchingMask:NSEventMaskKeyUp handler:^NSEvent*(NSEvent* event) {
      if (!(event.modifierFlags & NSEventModifierFlagCommand)) return event;
      [weak keyUp:event];
      return nil;
    }];
    return self;
}

- (BOOL)acceptsFirstResponder { return YES; }
- (BOOL)acceptsFirstMouse:(NSEvent*)event { return YES; }
- (BOOL)isOpaque { return YES; }

// MARK: Display

- (void)viewDidMoveToWindow {
    [super viewDidMoveToWindow];
    [_headroomLink invalidate];
    _headroomLink = [self displayLinkWithTarget:self selector:@selector(readHeadroom)];
    [_headroomLink addToRunLoop:NSRunLoop.mainRunLoop forMode:NSRunLoopCommonModes];
}

- (void)readHeadroom {
    if (_onHeadroom) _onHeadroom(float(self.window.screen.maximumExtendedDynamicRangeColorComponentValue));
}

- (void)setFrameSize:(NSSize)size {
    [super setFrameSize:size];
    [self updateDrawable];
}
- (void)viewDidChangeBackingProperties {
    [super viewDidChangeBackingProperties];
    [self updateDrawable];
}

- (void)updateDrawable {
    NSScreen* screen = self.window.screen ?: NSScreen.mainScreen;
    if (!screen || !_onDrawableChange || NSIsEmptyRect(self.bounds)) return;
    const NSSize points = self.bounds.size;
    const CGFloat scale = screen.backingScaleFactor;
    const strafe::DisplayInfo display = strafe::describe(screen);
    const double refreshRate = display.current.rate;
    strafe::Drawable d;
    if (NSEqualSizes(points, screen.frame.size)) {
        const strafe::RateChoice rate = strafe::chooseRate(display.modes, display.current, _picture.rate);
        d = strafe::drawableFor(display.panel, _picture, refreshRate, rate.mode ? refreshRate : rate.rate);
    } else {
        const strafe::PixelSize window{int(std::lround(points.width * scale)), int(std::lround(points.height * scale))};
        d = strafe::drawableFor({window}, {}, refreshRate, refreshRate);
    }
    _drawable = d;
    _metalLayer.contentsScale = d.pixels.width / points.width;
    _onDrawableChange(d);
}

// MARK: Mouse

- (void)attachMouse:(GCMouse*)mouse {
    // The framework documents these counts as raw, not affected by the system's tracking speed.
    mouse.handlerQueue = _mouseQueue;
    mouse.mouseInput.mouseMovedHandler = ^(GCMouseInput*, float dx, float dy) {
      const double now = CACurrentMediaTime();
      self->_lastRaw = now;
      if (self->_capturedNow) self->_onInput({.time = now, .kind = InputEvent::Kind::MouseMove, .dx = dx, .dy = -dy});
    };
}

- (void)moved:(NSEvent*)event {
    if (!_captured || CACurrentMediaTime() - _lastRaw < kRawMouseHolds) return;
    // Trackpads, and mice the GameController framework does not know.
    double dx = event.deltaX, dy = event.deltaY;
    if (event.subtype == NSEventSubtypeMouseEvent && event.CGEvent) {
        const double rawX = CGEventGetDoubleValueField(event.CGEvent, kCGEventUnacceleratedPointerMovementX);
        const double rawY = CGEventGetDoubleValueField(event.CGEvent, kCGEventUnacceleratedPointerMovementY);
        if (rawX != 0 || rawY != 0) dx = rawX, dy = rawY;
    }
    _onInput({.time = event.timestamp, .kind = InputEvent::Kind::MouseMove, .dx = float(dx), .dy = float(dy)});
}
- (void)mouseMoved:(NSEvent*)e { [self moved:e]; }
- (void)mouseDragged:(NSEvent*)e { [self moved:e]; }
- (void)rightMouseDragged:(NSEvent*)e { [self moved:e]; }
- (void)otherMouseDragged:(NSEvent*)e { [self moved:e]; }

- (void)button:(NSEvent*)event down:(BOOL)down {
    const auto code = KeyCode(strafe::kMouseButtonBase + event.buttonNumber);
    if (down && _onButton(code)) return;
    if (_captured) _onInput({.time = event.timestamp, .kind = down ? InputEvent::Kind::KeyDown : InputEvent::Kind::KeyUp, .key = code});
}
- (void)mouseDown:(NSEvent*)e { [self button:e down:YES]; }
- (void)mouseUp:(NSEvent*)e { [self button:e down:NO]; }
- (void)rightMouseDown:(NSEvent*)e { [self button:e down:YES]; }
- (void)rightMouseUp:(NSEvent*)e { [self button:e down:NO]; }
- (void)otherMouseDown:(NSEvent*)e { [self button:e down:YES]; }
- (void)otherMouseUp:(NSEvent*)e { [self button:e down:NO]; }

- (void)scrollWheel:(NSEvent*)event {
    CGFloat amount = event.scrollingDeltaY;
    if (event.hasPreciseScrollingDeltas) {
        if (event.momentumPhase != NSEventPhaseNone) return;
        _scrolled += amount;
        if (std::abs(_scrolled) < kTrackpadNotch) return;
        amount = std::exchange(_scrolled, 0);
    }
    if (amount == 0) return;
    // One event is one notch, whatever distance the system makes of it. It is a press and a release.
    const bool up = event.directionInvertedFromDevice ? amount < 0 : amount > 0;
    const KeyCode code = up ? strafe::kWheelUp : strafe::kWheelDown;
    if (_onButton(code) || !_captured) return;
    _onInput({.time = event.timestamp, .kind = InputEvent::Kind::KeyDown, .key = code});
    _onInput({.time = event.timestamp, .kind = InputEvent::Kind::KeyUp, .key = code});
}

- (void)setCaptured:(BOOL)captured {
    if (captured == _captured) return;
    _captured = captured;
    _capturedNow = captured;
    if (captured) {
        // Freeze the cursor inside the window, so that clicks cannot land in another app.
        const NSRect frame = self.window.frame;
        const CGFloat top = NSMaxY(NSScreen.screens.firstObject.frame);
        CGWarpMouseCursorPosition(CGPointMake(NSMidX(frame), top - NSMidY(frame)));
        CGAssociateMouseAndMouseCursorPosition(false);
        [NSCursor hide];
        // Ctrl+Space and Ctrl+arrows are ducking in the air here, not system shortcuts.
        _hotKeys = PushSymbolicHotKeyMode(kHIHotKeyModeAllDisabledExceptUniversalAccess);
    } else {
        CGAssociateMouseAndMouseCursorPosition(true);
        [NSCursor unhide];
        if (_hotKeys) PopSymbolicHotKeyMode(_hotKeys);
        _hotKeys = nullptr;
    }
}

// MARK: Keyboard

- (void)keyDown:(NSEvent*)event {
    if (_onKey(event) || event.isARepeat || !_captured) return;
    _onInput({.time = event.timestamp, .kind = InputEvent::Kind::KeyDown, .key = event.keyCode});
}
- (void)keyUp:(NSEvent*)event {
    if (_captured) _onInput({.time = event.timestamp, .kind = InputEvent::Kind::KeyUp, .key = event.keyCode});
}

- (void)flagsChanged:(NSEvent*)event {
    static const std::pair<KeyCode, NSUInteger> kKeys[] = {
        {kVK_Shift, NX_DEVICELSHIFTKEYMASK}, {kVK_RightShift, NX_DEVICERSHIFTKEYMASK}, {kVK_Control, NX_DEVICELCTLKEYMASK},
        {kVK_RightControl, NX_DEVICERCTLKEYMASK}, {kVK_Option, NX_DEVICELALTKEYMASK}, {kVK_RightOption, NX_DEVICERALTKEYMASK},
        {kVK_Command, NX_DEVICELCMDKEYMASK}, {kVK_RightCommand, NX_DEVICERCMDKEYMASK}};
    const NSUInteger before = std::exchange(_modifiers, event.modifierFlags);
    for (const auto& [key, mask] : kKeys) {
        const bool down = _modifiers & mask;
        if (down == bool(before & mask)) continue;
        if (down && _onButton(key)) continue;
        if (_captured) _onInput({.time = event.timestamp, .kind = down ? InputEvent::Kind::KeyDown : InputEvent::Kind::KeyUp, .key = key});
    }
}

- (void)pressHeldKeys:(const strafe::Bindings&)bindings {
    const double now = CACurrentMediaTime();
    // Not the jump key, which may be the press that chose "Resume".
    for (const strafe::Action a : {strafe::Action::Forward, strafe::Action::Back, strafe::Action::Left, strafe::Action::Right,
                                   strafe::Action::Duck, strafe::Action::Walk})
        for (const KeyCode key : bindings.keys(a))
            if (key < strafe::kMouseButtonBase && CGEventSourceKeyState(kCGEventSourceStateCombinedSessionState, key))
                _onInput({.time = now, .kind = InputEvent::Kind::KeyDown, .key = key});
}

@end
