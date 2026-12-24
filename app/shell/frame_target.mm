#import "shell/frame_target.h"

@implementation StrafeFrameTarget {
    void (^_frame)(CAMetalDisplayLinkUpdate*);
    NSThread* _thread;
}

- (instancetype)initWithFrame:(void (^)(CAMetalDisplayLinkUpdate*))frame {
    self = [super init];
    _frame = [frame copy];
    _thread = NSThread.currentThread;
    return self;
}

- (void)metalDisplayLink:(CAMetalDisplayLink*)link needsUpdate:(CAMetalDisplayLinkUpdate*)update {
    if (NSThread.currentThread == _thread) _frame(update);
}

@end
