#pragma once
#import <AppKit/AppKit.h>
#import <Metal/Metal.h>
#import <QuartzCore/QuartzCore.h>

#include <functional>

#include "game/input.h"
#include "shell/game_loop.h"

// The bare Metal layer, and the source of all keyboard and mouse input.
@interface SFGameView : NSView
@property(nonatomic, readonly) CAMetalLayer* metalLayer;
@property(nonatomic) BOOL captured;  // the mouse steers the game and the cursor is hidden

// Returns true if the event was used and must not reach the game.
@property(nonatomic) std::function<bool(NSEvent* event)> onKey;
@property(nonatomic) std::function<bool(strafe::KeyCode code)> onButton;
@property(nonatomic) std::function<void(const strafe::InputEvent&)> onInput;
@property(nonatomic) std::function<void(const strafe::Drawable&)> onDrawableChange;
@property(nonatomic) std::function<void(float headroom)> onHeadroom;
@property(nonatomic) std::function<void()> onMouseLost;  // unplugged or out of battery, its buttons will never come up

@property(nonatomic) strafe::PictureChoice picture;  // how to use a screen that the view covers
@property(nonatomic, readonly) strafe::Drawable drawable;  // what became of it

- (void)updateDrawable;
- (void)pressHeldKeys:(const strafe::Bindings&)bindings;  // keys that were already down when the game took over
@end

@interface SFGameWindow : NSWindow
@end

namespace strafe {

// Names the keys after the player's own keyboard layout, for example "Ö" where ANSI has ";".
void useKeyboardLayoutNames();

}  // namespace strafe
