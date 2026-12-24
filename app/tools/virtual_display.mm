// Pretends that a display is connected, to test the game on displays that are not there:
//
//     virtual_display 2560x1440@144,60 [hidpi]
//
// The first rate is in use, the others can be chosen. Prints the display's UUID, which the game stores as
// its "display", and unplugs it when the program is stopped. macOS has no public way to do this, so the
// tool uses private classes. It must never become a part of the app. Such a display does not say when
// it showed a picture, so it proves which size and rate the game takes, but nothing about the delay.
#import <ColorSync/ColorSync.h>
#import <CoreGraphics/CoreGraphics.h>
#import <Foundation/Foundation.h>

#include <cmath>
#include <cstdio>

@interface CGVirtualDisplayMode : NSObject
- (instancetype)initWithWidth:(unsigned)width height:(unsigned)height refreshRate:(double)rate;
@end

@interface CGVirtualDisplaySettings : NSObject
@property(nonatomic, retain) NSArray<CGVirtualDisplayMode*>* modes;
@property(nonatomic) unsigned hiDPI;
@end

@interface CGVirtualDisplayDescriptor : NSObject
@property(nonatomic, retain) dispatch_queue_t queue;
@property(nonatomic, retain) NSString* name;
@property(nonatomic) unsigned maxPixelsWide, maxPixelsHigh, vendorID, productID, serialNum;
@property(nonatomic) CGSize sizeInMillimeters;
@end

@interface CGVirtualDisplay : NSObject
- (instancetype)initWithDescriptor:(CGVirtualDisplayDescriptor*)descriptor;
- (BOOL)applySettings:(CGVirtualDisplaySettings*)settings;
@property(nonatomic, readonly) CGDirectDisplayID displayID;
@end

// macOS begins with the highest rate. The change lasts as long as this program.
static bool use(CGDirectDisplayID display, size_t width, double rate) {
    NSArray* modes = (__bridge_transfer NSArray*)CGDisplayCopyAllDisplayModes(display, nullptr);
    for (id item in modes) {
        CGDisplayModeRef mode = (__bridge CGDisplayModeRef)item;
        if (CGDisplayModeGetWidth(mode) != width || fabs(CGDisplayModeGetRefreshRate(mode) - rate) > 0.5) continue;
        CGDisplayConfigRef change;
        if (CGBeginDisplayConfiguration(&change) != kCGErrorSuccess) return false;
        CGConfigureDisplayWithDisplayMode(change, display, mode, nullptr);
        return CGCompleteDisplayConfiguration(change, kCGConfigureForAppOnly) == kCGErrorSuccess;
    }
    return false;
}

int main(int count, const char** words) {
    @autoreleasepool {
        unsigned width = 0, height = 0;
        int read = 0;
        if (count < 2 || sscanf(words[1], "%ux%u@%n", &width, &height, &read) != 2 || !read) {
            fprintf(stderr, "Usage: virtual_display <width>x<height>@<rate>[,<rate>...] [hidpi]\n");
            return 2;
        }
        const bool hidpi = count > 2 && !strcmp(words[2], "hidpi");
        const unsigned scale = hidpi ? 2 : 1;
        NSArray<NSString*>* rates = [@(words[1] + read) componentsSeparatedByString:@","];
        NSMutableArray* modes = [NSMutableArray new];
        for (NSString* rate in rates)
            [modes addObject:[[CGVirtualDisplayMode alloc] initWithWidth:width / scale height:height / scale refreshRate:rate.doubleValue]];

        CGVirtualDisplayDescriptor* descriptor = [CGVirtualDisplayDescriptor new];
        descriptor.queue = dispatch_get_main_queue();
        descriptor.name = [NSString stringWithFormat:@"Test %ux%u", width, height];
        descriptor.maxPixelsWide = width;
        descriptor.maxPixelsHigh = height;
        descriptor.sizeInMillimeters = CGSizeMake(width * 0.2331, height * 0.2331);  // 109 pixels per inch
        descriptor.vendorID = 0x5354;
        descriptor.productID = width;
        descriptor.serialNum = height;
        CGVirtualDisplay* display = [[CGVirtualDisplay alloc] initWithDescriptor:descriptor];
        CGVirtualDisplaySettings* settings = [CGVirtualDisplaySettings new];
        settings.modes = modes;
        settings.hiDPI = hidpi;
        bool works = display && [display applySettings:settings];
        for (int i = 0; works && i < 50 && !CGDisplayIsActive(display.displayID); ++i) [NSThread sleepForTimeInterval:0.1];
        works = works && CGDisplayIsActive(display.displayID);
        if (!works || !use(display.displayID, width / scale, rates.firstObject.doubleValue)) {
            fprintf(stderr, "macOS refused the display%s.\n", works ? "'s rate" : "");
            return 1;
        }
        CFUUIDRef uuid = CGDisplayCreateUUIDFromDisplayID(display.displayID);
        printf("%s\n", uuid ? [(__bridge_transfer NSString*)CFUUIDCreateString(nullptr, uuid) UTF8String] : "");
        fflush(stdout);
        dispatch_main();
    }
}
