#import "shell/frame_target.h"

#include <thread>

#include "tests/check.h"

// macOS once called the main thread while the game thread drew, and the game crashed on starting a map.
TEST(only_the_thread_that_draws_gets_frames) {
    __block int frames = 0;
    StrafeFrameTarget* target = [[StrafeFrameTarget alloc] initWithFrame:^(CAMetalDisplayLinkUpdate*) { ++frames; }];
    CAMetalDisplayLink* link = nil;
    CAMetalDisplayLinkUpdate* update = nil;
    [target metalDisplayLink:link needsUpdate:update];
    CHECK(frames == 1);
    std::thread([&] { [target metalDisplayLink:link needsUpdate:update]; }).join();
    CHECK(frames == 1);
    [target metalDisplayLink:link needsUpdate:update];
    CHECK(frames == 2);
}
