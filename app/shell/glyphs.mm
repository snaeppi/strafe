#include "shell/glyphs.h"

#import <AppKit/AppKit.h>
#import <CoreText/CoreText.h>

#include <algorithm>
#include <cmath>

namespace strafe {
namespace {

constexpr int kAtlas = 2048;
constexpr size_t kMaxLines = 256;  // the timer makes a new string every frame

// Sizes in HUD points. One point is two pixels on the built-in display.
NSFont* makeFont(Font font, float scale) {
    const auto wide = [&](CGFloat size, NSFontWeight weight) {
        NSFont* f = [NSFont systemFontOfSize:size * scale weight:weight width:NSFontWidthExpanded];
        // Digits of equal width, so that running numbers do not jitter.
        NSFontDescriptor* d = [f.fontDescriptor fontDescriptorByAddingAttributes:@{
            NSFontFeatureSettingsAttribute : @[ @{NSFontFeatureTypeIdentifierKey : @(kNumberSpacingType),
                                                  NSFontFeatureSelectorIdentifierKey : @(kMonospacedNumbersSelector)} ]
        }];
        return [NSFont fontWithDescriptor:d size:0];
    };
    switch (font) {
        case Font::Speed: return wide(50, NSFontWeightBold);
        case Font::Timer: return wide(21, NSFontWeightSemibold);
        case Font::Label: return wide(12.5, NSFontWeightMedium);
        case Font::Text: return [NSFont systemFontOfSize:16 * scale weight:NSFontWeightMedium];
        case Font::Key: return wide(11, NSFontWeightBold);
        case Font::Count: break;
    }
    return nil;
}

// Three box blurs are close to a Gaussian.
void blur(std::vector<uint8_t>& image, int width, int height, int radius) {
    std::vector<uint8_t> line(size_t(std::max(width, height)));
    const auto pass = [&](uint8_t* p, int count, int stride) {
        int sum = 0;
        const int window = 2 * radius + 1;
        for (int i = 0; i < count; ++i) line[size_t(i)] = p[i * stride];
        for (int i = -radius; i < count; ++i) {
            if (i + radius < count) sum += line[size_t(i + radius)];
            if (i - radius - 1 >= 0) sum -= line[size_t(i - radius - 1)];
            if (i >= 0) p[i * stride] = uint8_t(sum / window);
        }
    };
    for (int n = 0; n < 3; ++n) {
        for (int y = 0; y < height; ++y) pass(&image[size_t(y * width)], width, 1);
        for (int x = 0; x < width; ++x) pass(&image[size_t(x)], height, width);
    }
}

}  // namespace

GlyphAtlas::GlyphAtlas(id<MTLDevice> device, float scale) : device_(device), scale_(scale), pixels_(size_t(kAtlas) * kAtlas) {
    for (int f = 0; f < int(Font::Count); ++f) fonts_.push_back(makeFont(Font(f), scale));
}

GlyphAtlas::Slot GlyphAtlas::place(const std::vector<uint8_t>& image, int width, int height, float left, float top) {
    if (nextX_ + width + 1 > kAtlas) nextX_ = 1, nextY_ += rowHeight_ + 1, rowHeight_ = 0;
    if (nextY_ + height + 1 > kAtlas) return {};  // full: the glyph is left out
    for (int y = 0; y < height; ++y)
        std::copy_n(&image[size_t(y * width)], width, &pixels_[size_t((nextY_ + y) * kAtlas + nextX_)]);
    const Slot slot{{float(nextX_) / kAtlas, float(nextY_) / kAtlas, float(nextX_ + width) / kAtlas, float(nextY_ + height) / kAtlas},
                    left, top, float(width), float(height)};
    nextX_ += width + 1;
    rowHeight_ = std::max(rowHeight_, height);
    dirty_ = true;
    return slot;
}

const GlyphAtlas::Glyph& GlyphAtlas::glyph(const Placed& placed) {
    const auto key = std::make_pair(placed.font, placed.glyph);
    if (const auto it = glyphs_.find(key); it != glyphs_.end()) return it->second;

    CTFontRef font = (CTFontRef)placed.font;
    const CGGlyph id = placed.glyph;
    CGRect box = CTFontGetBoundingRectsForGlyphs(font, kCTFontOrientationHorizontal, &id, nullptr, 1);
    Glyph& g = glyphs_[key];
    if (CGRectIsEmpty(box)) return g = {};

    const int radius = std::max(1, int(std::lround(CTFontGetSize(font) * 0.055 + scale_ * 0.6)));
    const int margin = radius * 3 + 2;
    const int left = int(std::floor(box.origin.x)) - margin, bottom = int(std::floor(box.origin.y)) - margin;
    const int width = int(std::ceil(CGRectGetMaxX(box))) + margin - left, height = int(std::ceil(CGRectGetMaxY(box))) + margin - bottom;
    std::vector<uint8_t> ink(size_t(width * height));
    CGContextRef context = CGBitmapContextCreate(ink.data(), size_t(width), size_t(height), 8, size_t(width), nullptr, kCGImageAlphaOnly);
    const CGPoint origin = CGPointMake(-left, -bottom);
    CTFontDrawGlyphs(font, &id, &origin, 1, context);
    CGContextRelease(context);

    std::vector<uint8_t> halo = ink;
    blur(halo, width, height, radius);
    for (uint8_t& h : halo) h = uint8_t(std::min(255, h * 9 / 4));  // thin strokes need as much support as thick ones

    // Crop the ink, whose margin exists only for the blur.
    const int inner = margin - 1, w = width - 2 * inner, h = height - 2 * inner;
    std::vector<uint8_t> cropped(size_t(w * h));
    for (int y = 0; y < h; ++y) std::copy_n(&ink[size_t((y + inner) * width + inner)], w, &cropped[size_t(y * w)]);
    g.halo = place(halo, width, height, float(left), float(-(bottom + height)));
    g.ink = place(cropped, w, h, float(left + inner), float(-(bottom + height) + inner));
    return g;
}

const GlyphAtlas::Line& GlyphAtlas::layout(Font font, const std::string& text) {
    const std::string key = char('0' + int(font)) + text;
    if (const auto it = lines_.find(key); it != lines_.end()) return it->second;
    if (lines_.size() >= kMaxLines) lines_.clear();

    NSAttributedString* string = [[NSAttributedString alloc] initWithString:[NSString stringWithUTF8String:text.c_str()] ?: @""
                                                                 attributes:@{NSFontAttributeName : fonts_[size_t(font)]}];
    CTLineRef ct = CTLineCreateWithAttributedString((__bridge CFAttributedStringRef)string);
    Line line;
    CGFloat ascent = 0, descent = 0;
    line.size.width = float(CTLineGetTypographicBounds(ct, &ascent, &descent, nullptr));
    line.size.ascent = float(ascent), line.size.descent = float(descent);
    line.size.capHeight = float(CTFontGetCapHeight((__bridge CTFontRef)fonts_[size_t(font)]));
    for (id item in (__bridge NSArray*)CTLineGetGlyphRuns(ct)) {
        CTRunRef run = (__bridge CTRunRef)item;
        const auto count = size_t(CTRunGetGlyphCount(run));
        std::vector<CGGlyph> ids(count);
        std::vector<CGPoint> positions(count);
        CTRunGetGlyphs(run, CFRangeMake(0, 0), ids.data());
        CTRunGetPositions(run, CFRangeMake(0, 0), positions.data());
        id runFont = ((__bridge NSDictionary*)CTRunGetAttributes(run))[(__bridge NSString*)kCTFontAttributeName];
        // Core Text may hand out equal fonts as different objects. Share one per distinct font.
        const auto known = std::ranges::find_if(keepAlive_, [&](id f) { return [f isEqual:runFont]; });
        if (known != keepAlive_.end()) runFont = *known;
        else keepAlive_.push_back(runFont);
        for (size_t i = 0; i < count; ++i) line.glyphs.push_back({ids[i], (__bridge const void*)runFont, float(positions[i].x)});
    }
    CFRelease(ct);
    return lines_[key] = std::move(line);
}

TextSize GlyphAtlas::measure(Font font, const std::string& text) { return layout(font, text).size; }

void GlyphAtlas::draw(std::vector<bhop::OverlayQuad>& quads, Font font, const std::string& text, float x, float y,
                      const float (&color)[4], float halo) {
    const Line& line = layout(font, text);
    const auto add = [&](const Slot& s, float penX, const float (&c)[4]) {
        if (s.width <= 0) return;
        bhop::OverlayQuad q{.rect = {std::round(penX) + s.left, std::round(y) + s.top, s.width, s.height},
                            .uv = {s.uv[0], s.uv[1], s.uv[2], s.uv[3]}, .color = {c[0], c[1], c[2], c[3]}};
        q.textured = 1;
        quads.push_back(q);
    };
    const float shade[4] = {0, 0, 0, halo * color[3]};
    if (halo > 0) for (const Placed& p : line.glyphs) add(glyph(p).halo, x + p.x, shade);
    for (const Placed& p : line.glyphs) add(glyph(p).ink, x + p.x, color);
}

id<MTLTexture> GlyphAtlas::texture() {
    if (!dirty_) return texture_;
    // A new texture each time, because the GPU may still be reading the old one.
    MTLTextureDescriptor* d = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatR8Unorm width:kAtlas height:kAtlas mipmapped:NO];
    d.usage = MTLTextureUsageShaderRead;
    d.storageMode = MTLStorageModeShared;
    texture_ = [device_ newTextureWithDescriptor:d];
    texture_.label = @"HUD glyphs";
    [texture_ replaceRegion:MTLRegionMake2D(0, 0, kAtlas, kAtlas) mipmapLevel:0 withBytes:pixels_.data() bytesPerRow:kAtlas];
    dirty_ = false;
    return texture_;
}

}  // namespace strafe
