#import "shell/game_loop.h"

#import <Metal/Metal.h>

#include "audio/mixer.h"
#include "tests/check.h"

using namespace strafe;

namespace {

bool loads(GameLoop& loop, double seconds) {
    const auto loaded = std::make_shared<std::atomic<bool>>(false);
    loop.loadMap(TEST_MAP, [loaded](Game&) { *loaded = true; }, [](std::string why) { printf("%s\n", why.c_str()); });
    for (const double end = CACurrentMediaTime() + seconds; !*loaded && CACurrentMediaTime() < end;) [NSThread sleepForTimeInterval:0.005];
    return *loaded;
}

}  // namespace

// The loading screen covers the picture. All buffers then stay in use, and macOS asks for no more
// pictures until the loading screen is gone, which waits for the map.
TEST(a_map_loads_while_all_buffers_are_in_use) {
    CAMetalLayer* layer = [CAMetalLayer layer];
    layer.device = MTLCreateSystemDefaultDevice();
    layer.pixelFormat = MTLPixelFormatRGBA16Float;
    layer.drawableSize = CGSizeMake(64, 64);
    // The game's first picture takes the third and last one.
    NSArray* const inUse = @[ [layer nextDrawable], [layer nextDrawable] ];

    audio::Mixer mixer;
    GameLoop loop(layer, mixer, [](GameEvent) {});
    loop.start();
    CHECK(loads(loop, 20));
    [NSThread sleepForTimeInterval:0.3];
    CHECK(loads(loop, 2));
    loop.stop();
    CHECK(inUse.count == 2);
}
