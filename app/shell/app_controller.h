#pragma once
#import <AppKit/AppKit.h>

#include "shell/options.h"

// Owns the window and decides what happens next: title, loading, playing, paused, finished, watching.
@interface SFAppController : NSObject <NSApplicationDelegate, NSWindowDelegate>
- (instancetype)initWithOptions:(strafe::Options)options;
@end
