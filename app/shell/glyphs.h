#pragma once
// Text for the HUD, rasterised with Core Text at the exact pixel size it is drawn at.
#import <Metal/Metal.h>

#include <map>
#include <string>
#include <unordered_map>
#include <vector>

#include "bhop/renderer.h"

namespace strafe {

enum class Font : uint8_t { Speed, Timer, Label, Text, Key, Count };

struct TextSize {
    float width, ascent, descent, capHeight;
};

class GlyphAtlas {
public:
    // `scale` is pixels per HUD point.
    GlyphAtlas(id<MTLDevice> device, float scale);

    float scale() const { return scale_; }
    id<MTLTexture> texture();  // uploads glyphs that were added since the last call

    TextSize measure(Font font, const std::string& text);
    // Appends quads with the baseline's left end at (x, y). A soft dark halo is drawn first, so that
    // text stays readable on a bright sky.
    void draw(std::vector<bhop::OverlayQuad>& quads, Font font, const std::string& text, float x, float y,
              const float (&color)[4], float halo);

private:
    struct Slot {
        float uv[4];
        float left, top, width, height;  // pixels from the pen position, y down
    };
    struct Glyph {
        Slot ink, halo;
    };
    struct Placed {
        uint16_t glyph;
        const void* font;  // CTFont of the run, which differs from the asked font for rare symbols
        float x;
    };
    struct Line {
        std::vector<Placed> glyphs;
        TextSize size;
    };
    const Line& layout(Font font, const std::string& text);
    const Glyph& glyph(const Placed& placed);
    Slot place(const std::vector<uint8_t>& pixels, int width, int height, float left, float top);

    id<MTLDevice> device_;
    float scale_;
    std::vector<id> fonts_;      // CTFont per Font
    std::vector<id> keepAlive_;  // fallback fonts, so that the pointers in the cache stay valid
    std::map<std::pair<const void*, uint16_t>, Glyph> glyphs_;
    std::unordered_map<std::string, Line> lines_;
    std::vector<uint8_t> pixels_;
    int nextX_ = 1, nextY_ = 1, rowHeight_ = 0;
    bool dirty_ = true;
    id<MTLTexture> texture_ = nil;
};

}  // namespace strafe
