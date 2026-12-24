#pragma once
#import <QuartzCore/QuartzCore.h>

// Receives the frames of a display link for the thread that creates it. While the app starts, macOS
// now and then delivers one on the main thread instead, at the same time as this thread works on
// another. Those are dropped.
@interface StrafeFrameTarget : NSObject <CAMetalDisplayLinkDelegate>
- (instancetype)initWithFrame:(void (^)(CAMetalDisplayLinkUpdate* update))frame;
@end
