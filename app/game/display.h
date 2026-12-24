#pragma once
// Which picture goes where on a display, and how often. Pure rules, fed with what the displays say
// about themselves.
#include <cstdint>
#include <optional>
#include <span>
#include <string>
#include <vector>

namespace strafe {

struct PixelSize {
    int width = 0, height = 0;
    bool operator==(const PixelSize&) const = default;
};

enum class Aspect : uint8_t { Display, Ratio16x10, Ratio16x9, Ratio4x3 };

// What the player chose about the full-screen picture. Kept as numbers that mean the same on any
// display. Where one does not offer them, the nearest it has is used, and the choice stays.
struct PictureChoice {
    std::string display;  // its UUID, empty for the one the game is on
    Aspect aspect = Aspect::Display;
    float height = 0;     // pixels, 0 for as many as fit
    bool stretched = false;
    float rate = 0;       // Hz, 0 for the highest
    bool operator==(const PictureChoice&) const = default;
};

struct PanelShape {
    PixelSize pixels;
    int notch = 0;  // rows at the top that the camera interrupts
};

// What to draw for, if the desktop runs at `mode` on a panel with `native` pixels. The system scales a
// desktop of the same shape to the panel, and the game can do better. Only external displays can be
// sent fewer pixels, and then more would be wasted. Another shape is all that the display gets to see.
PixelSize panelPixels(PixelSize native, PixelSize mode, bool builtIn);

// The sizes offered for an aspect ratio. The first one needs no scaling.
std::vector<PixelSize> pictureSizes(const PanelShape& panel, Aspect aspect, bool stretched);
size_t nearestSize(std::span<const PixelSize> sizes, float height);

struct PictureLayout {
    PixelSize size;                  // as it is drawn
    int x = 0, y = 0;                // where it is shown, in pixels of the panel
    PixelSize shown;
    bool operator==(const PictureLayout&) const = default;
};
PictureLayout layOut(const PanelShape& panel, const PictureChoice& choice);

// What the renderer and the HUD draw into.
struct Drawable {
    PixelSize pixels;
    PictureLayout picture;
    int safeTop = 0;          // rows of the picture that the notch covers
    double refreshRate = 60;  // of the display
    double frameRate = 60;    // wanted, a whole fraction of it
    // The picture fills it pixel by pixel, so that it can go to the display without another step.
    bool direct() const { return picture.size == pixels && picture.shown == pixels; }
    bool operator==(const Drawable&) const = default;
};
Drawable drawableFor(const PanelShape& panel, const PictureChoice& choice, double refreshRate, double frameRate);

struct DisplayMode {
    PixelSize points, pixels;
    double rate = 0;
    bool operator==(const DisplayMode&) const = default;
};

// The rates of all modes that look like `current`, highest first. Those that nobody can tell apart,
// such as 60 and 59.94, count as one. Those below are for films and television, and at 50 Hz the
// built-in display often leaves out pictures that are ready in time.
std::vector<double> refreshRates(std::span<const DisplayMode> modes, const DisplayMode& current);
size_t nearestRate(std::span<const double> rates, float wanted);

struct RateChoice {
    double rate;                      // pictures per second
    std::optional<DisplayMode> mode;  // to switch to, if the current one cannot show that rate
};
RateChoice chooseRate(std::span<const DisplayMode> modes, const DisplayMode& current, float wanted);

// As the player reads them, "2560 × 1440" and "144 Hz".
std::string sizeText(PixelSize size);
std::string rateText(double rate);

// New picture settings are tried before they are kept, because the player might not see the menu any
// more. First they are only shown in the menu, then used, then kept or taken back.
class PictureTrial {
public:
    explicit PictureTrial(PictureChoice kept = {}) : kept_(kept), used_(kept), shown_(kept) {}

    const PictureChoice& kept() const { return kept_; }
    const PictureChoice& used() const { return used_; }
    const PictureChoice& shown() const { return shown_; }

    void edit(const PictureChoice& choice) { shown_ = choice; }
    bool edited() const { return shown_ != used_; }
    void use() { used_ = shown_; }
    void keep() { kept_ = shown_ = used_; }
    void goBack() { used_ = shown_ = kept_; }

private:
    PictureChoice kept_, used_, shown_;
};

}  // namespace strafe
