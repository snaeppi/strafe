// Renders small worlds whose colours can be worked out by hand and checks the pixels.
#include <algorithm>
#include <bit>
#include <cmath>
#include <fstream>
#include <memory>

#include "check.h"
#include "diagnostics.h"
#include "offscreen.h"
#include "pack.h"
#include "packed_texture.h"
#include "test_map.h"
#include "texel_prediction.h"

using namespace bhop;
using test::TestMap;

namespace {

constexpr uint32_t kSize = 128;
constexpr float kTolerance = 0.006f;

id<MTLDevice> device() {
    static id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    return device;
}
std::unique_ptr<Renderer> newRenderer() {
    std::string error;
    std::unique_ptr<Renderer> renderer = Renderer::create(device(), kOffscreenFormat, error);
    if (!renderer) test::report(__FILE__, __LINE__, error);
    return renderer;
}
Renderer& renderer() {
    static const std::unique_ptr<Renderer> shared = newRenderer();
    return *shared;
}

void load(TestMap& map) {
    std::string error;
    if (!renderer().loadMap(map.write(), error)) test::report(__FILE__, __LINE__, error);
}

Shot lookAt(Vec3 eye, Vec3 target) {
    const Vec3 direction = normalize(target - eye);
    Shot shot;
    shot.view.eye = eye;
    shot.view.yaw = std::atan2(direction.y, direction.x) * 180 / float(M_PI);
    shot.view.pitch = -std::asin(direction.z) * 180 / float(M_PI);
    shot.settings.bloom = false;
    return shot;
}
Image render(const Shot& shot, uint32_t size = kSize) {
    std::string error;
    Image image = renderImage(renderer(), device(), size, size, shot, error);
    if (image.pixels.empty()) {
        test::report(__FILE__, __LINE__, error);
        image = {size, size, std::vector<simd_float4>(size_t(size) * size)};
    }
    return image;
}
// The colour in the middle of the picture, where there is no vignette.
simd_float3 center(const Shot& shot) { return render(shot).at(kSize / 2, kSize / 2); }

void checkColor(int line, simd_float3 actual, simd_float3 expected, float tolerance) {
    if (simd_reduce_max(simd_abs(actual - expected)) <= tolerance) return;
    char text[160];
    std::snprintf(text, sizeof(text), "colour is %.4f %.4f %.4f, expected %.4f %.4f %.4f", actual.x, actual.y, actual.z, expected.x, expected.y, expected.z);
    test::report(__FILE__, line, text);
}
#define CHECK_COLOR(actual, expected, tolerance) checkColor(__LINE__, actual, expected, tolerance)
#define CHECK_GREY(actual, expected, tolerance) checkColor(__LINE__, actual, simd_float3(expected), tolerance)

// The tone curve leaves values from 0.2 to 0.5 alone, so most tests stay in that range.
simd_float3 displayP3(simd_float3 rec709) {
    return simd_mul(simd_matrix(simd_float3{0.8225f, 0.0332f, 0.0171f}, simd_float3{0.1775f, 0.9668f, 0.0724f}, simd_float3{0, 0, 0.9105f}), rec709);
}

constexpr Vec3 kX{1, 0, 0}, kY{0, 1, 0};
void floor(TestMap& map, uint32_t material, float halfSize = 400) {
    map.quad(material, {-halfSize, -halfSize, 0}, kX * (2 * halfSize), kY * (2 * halfSize));
}
const Vec3 kAbove{0, -100, 160};

}  // namespace

// ---- Known colours ----

TEST(lightmap_lights_a_surface_with_the_stored_value) {
    TestMap map;
    floor(map, map.material({0.5f, 0.5f, 0.5f}));
    map.lightmap({Vec3{0.7f, 0.7f, 0.7f}, Vec3{0.7f, 0.7f, 0.7f}, Vec3{0.7f, 0.7f, 0.7f}});
    load(map);
    CHECK_GREY(center(lookAt(kAbove, {})), 0.35f, kTolerance);
}

TEST(lightmap_layers_light_the_sides_they_face) {
    // A normal map that leans the surface along +u, so that only layer 0 of kLightmapBasis faces it.
    TestMap map;
    const uint32_t leaning = map.material({1, 1, 1});
    map.materials[leaning].normalTexture = map.texture("lean.png", {uint8_t(std::lround(127.5f + 127.5f * 0.8165f)), 128, uint8_t(std::lround(127.5f + 127.5f * 0.5774f)), 255}, true);
    floor(map, leaning);
    map.lightmap({Vec3{0.4f, 0.4f, 0.4f}, Vec3{}, Vec3{}});
    load(map);
    CHECK_GREY(center(lookAt(kAbove, {})), 0.4f, 0.01f);
}

TEST(sun_lights_a_surface_by_its_angle) {
    TestMap map;
    floor(map, map.material({0.5f, 0.5f, 0.5f}));
    map.environment.sunDirection = normalize(Vec3{-3, 0, 4});
    map.environment.sunRadiance[0] = map.environment.sunRadiance[1] = map.environment.sunRadiance[2] = 0.9f;
    load(map);
    // 0.5 x 0.9 x 0.8, plus the faint sheen of a rough surface, which is under 2% of the light.
    const simd_float3 color = center(lookAt(kAbove, {}));
    CHECK_GREY(color, 0.367f, 0.008f);
}

TEST(colour_textures_are_srgb_and_become_display_p3) {
    TestMap map;
    const uint32_t painted = map.material({1, 1, 1});
    map.materials[painted].baseColorTexture = map.texture("paint.png", {188, 160, 140, 255}, false);  // linear 0.503, 0.352, 0.263
    floor(map, painted);
    map.lightmap({Vec3{0.95f, 0.95f, 0.95f}, Vec3{0.95f, 0.95f, 0.95f}, Vec3{0.95f, 0.95f, 0.95f}});
    load(map);
    CHECK_COLOR(center(lookAt(kAbove, {})), displayP3(0.95f * simd_float3{0.503f, 0.352f, 0.263f}), 0.01f);
}

TEST(tone_curve_keeps_midtones_and_uses_the_headroom) {
    TestMap map;
    const float brightness[] = {0.05f, 0.3f, 1, 4, 40};
    for (int i = 0; i < 5; ++i) {
        const float b = brightness[i];
        map.quad(map.material({}, {b, b, b}), {-400, float(i) * 1000 - 400, 0}, kX * 800, kY * 800);
    }
    load(map);
    const auto shown = [](int i, float headroom) {
        const Vec3 target{0, float(i) * 1000, 0};
        Shot shot = lookAt(target + kAbove, target);
        shot.settings.edrHeadroom = headroom;
        return center(shot).x;
    };
    for (const float headroom : {1.0f, 2.0f, 8.0f}) {
        CHECK(shown(0, headroom) > 0.02f && shown(0, headroom) < 0.05f);  // the toe adds contrast
        CHECK_NEAR(shown(1, headroom), 0.3f, kTolerance);
        for (int i = 1; i < 5; ++i) CHECK(shown(i, headroom) > shown(i - 1, headroom));
        CHECK(shown(4, headroom) <= headroom + 0.01f);
        CHECK(shown(4, headroom) > 0.9f * headroom);
    }
    CHECK(shown(3, 8) > 2 * shown(3, 1));  // a bright thing gets brighter on a display that can show it
}

TEST(exposure_setting_counts_in_stops) {
    TestMap map;
    floor(map, map.material({}, {0.22f, 0.22f, 0.22f}));
    load(map);
    Shot shot = lookAt(kAbove, {});
    shot.settings.exposureStops = 1;
    CHECK_GREY(center(shot), 0.44f, kTolerance);
}

TEST(fog_covers_with_distance) {
    TestMap map;
    map.quad(map.material({}, {0.2f, 0.2f, 0.2f}), {1000, 4000, -4000}, kY * -8000, {0, 0, 8000});
    map.environment.fogColor[0] = map.environment.fogColor[1] = map.environment.fogColor[2] = 0.45f;
    map.environment.fogDensity = std::log(2.0f) / 1000;  // half the light survives 1000 units
    load(map);
    CHECK_GREY(center(lookAt({}, {1000, 0, 0})), 0.325f, kTolerance);
}

// ---- Shadows ----

namespace {
// A wall across x = 0 that throws its shadow 300 units towards +x.
void sunnyWall(TestMap& map, float thickness) {
    const uint32_t grey = map.material({0.5f, 0.5f, 0.5f});
    floor(map, grey, 6000);
    map.box(grey, {-thickness, -2000, 0}, {0, 2000, 300});
    map.environment.sunDirection = normalize(Vec3{-1, 0, 1});
    map.environment.sunRadiance[0] = map.environment.sunRadiance[1] = map.environment.sunRadiance[2] = 0.9f;
}
constexpr float kSunlit = 0.32f;  // 0.5 x 0.9 x cos 45 degrees
}  // namespace

TEST(shadow_falls_where_the_wall_blocks_the_sun) {
    for (const float thickness : {64.0f, 2.0f}) {
        TestMap map;
        sunnyWall(map, thickness);
        load(map);
        for (const float x : {0.5f, 2.0f, 20.0f, 150.0f, 290.0f}) {
            CHECK_GREY(center(lookAt({x + 5, 0, 20}, {x, 0, 0})), 0, 0.004f);  // from half a metre, up to the wall's foot
        }
        for (const float x : {-thickness - 1, -thickness - 100, 310.0f, 1000.0f}) {
            CHECK_GREY(center(lookAt({x + (x < 0 ? -5 : 5), 0, 20}, {x, 0, 0})), kSunlit, 0.012f);
        }
    }
}

TEST(a_shadow_only_block_is_in_the_way_of_the_sun_and_not_seen) {
    TestMap map;
    floor(map, map.material({0.5f, 0.5f, 0.5f}), 600);
    map.environment.sunDirection = normalize(Vec3{-1, 0, 1});
    map.environment.sunRadiance[0] = map.environment.sunRadiance[1] = map.environment.sunRadiance[2] = 0.9f;
    const uint32_t hidden = map.material({1, 1, 1});
    map.materials[hidden].flags = bmap::kMaterialShadowOnly;
    map.box(hidden, {-64, -300, 0.5f}, {-0.5f, 300, 300});
    load(map);
    CHECK_GREY(center(lookAt({5, 0, 20}, {1, 0, 0})), 0, 0.004f);
    CHECK_GREY(center(lookAt({-10, 0, 400}, {-300, 0, 0})), kSunlit, 0.012f);  // through the block
}

TEST(shadow_is_right_from_far_away) {
    TestMap map;
    sunnyWall(map, 64);
    load(map);
    const auto from = [](float x) {
        Shot shot = lookAt({x + 3000, 0, 4000}, {x, 0, 0});  // 5000 units away
        shot.view.fovY = 10;
        return center(shot);
    };
    CHECK_GREY(from(100), 0, 0.004f);
    CHECK_GREY(from(280), 0, 0.004f);
    CHECK_GREY(from(330), kSunlit, 0.012f);
    CHECK_GREY(from(-600), kSunlit, 0.012f);
}

TEST(sunlit_surfaces_have_no_acne) {
    TestMap map;
    const uint32_t grey = map.material({0.5f, 0.5f, 0.5f});
    floor(map, grey, 6000);
    map.box(grey, {500, 500, 0}, {600, 600, 100});
    map.environment.sunDirection = normalize(Vec3{-1, 0, 0.12f});  // grazing the floor
    map.environment.sunRadiance[0] = map.environment.sunRadiance[1] = map.environment.sunRadiance[2] = 4;
    load(map);
    for (const float height : {30.0f, 600.0f, 4000.0f}) {
        const Image image = render(lookAt({-3000, -3000, height}, {-2999, -3000, 0}));
        const float expected = image.at(kSize / 2, kSize / 2).x;
        CHECK(expected > 0.15f);
        float darkest = 1;
        for (uint32_t y = kSize / 4; y < kSize * 3 / 4; ++y) {
            for (uint32_t x = kSize / 4; x < kSize * 3 / 4; ++x) darkest = std::min(darkest, image.at(x, y).x);
        }
        CHECK(darkest > 0.85f * expected);
    }
}

TEST(curved_surfaces_do_not_shadow_themselves) {
    // A wide bowl made of flat strips. Next to every fold the neighbour rises above the strip's plane.
    constexpr float kRadius = 4000, kReach = 3000, kStrip = 400;
    TestMap map;
    map.curvedFloor(map.material({0.5f, 0.5f, 0.5f}), kReach, kStrip, [](float x) { return x * x / (2 * kRadius); });
    map.environment.sunDirection = normalize(Vec3{0.6f, 0, 0.8f});
    map.environment.sunRadiance[0] = map.environment.sunRadiance[1] = map.environment.sunRadiance[2] = 0.7f;
    load(map);
    const auto floorAt = [](float x) { return center(lookAt({x + 1, 0, 700}, {x, 0, x * x / (2 * kRadius)})).x; };
    float before = floorAt(-1500);
    for (float x = -1480; x < 1500; x += 20) {
        const float now = floorAt(x);
        CHECK_NEAR(now, before, 0.004f);
        before = now;
    }
}

TEST(a_low_step_does_not_darken_the_floor_beside_it) {
    // On a floor this large the texels of the shadow pages are wider than the step's shadow.
    TestMap map;
    const uint32_t grey = map.material({0.5f, 0.5f, 0.5f});
    floor(map, grey, 12000);
    map.box(grey, {-20, -2000, -1}, {20, 2000, 0.3f});
    map.environment.sunDirection = normalize(Vec3{-1, 0, 1});
    map.environment.sunRadiance[0] = map.environment.sunRadiance[1] = map.environment.sunRadiance[2] = 0.9f;
    load(map);
    for (const float x : {-30.0f, -21.0f, 21.0f, 23.0f, 30.0f}) CHECK_GREY(center(lookAt({x + 5, 0, 60}, {x, 0, 0})), kSunlit, 0.012f);
}

TEST(the_narrow_face_of_a_step_is_lit_evenly) {
    // The face is so low that the shadow pages show the floor or the top in its place.
    TestMap map;
    const uint32_t grey = map.material({0.5f, 0.5f, 0.5f});
    floor(map, grey, 12000);
    map.box(grey, {-20, -2000, -1}, {20, 2000, 1});
    map.environment.sunDirection = normalize(Vec3{-0.5f, 0.5f, 1});
    map.environment.sunRadiance[0] = map.environment.sunRadiance[1] = map.environment.sunRadiance[2] = 0.9f;
    load(map);
    float darkest = 1, brightest = 0;
    for (float y = -200; y <= 200; y += 7) {
        const float value = center(lookAt({-60, y, 20}, {-20, y, 0.5f})).x;
        darkest = std::min(darkest, value);
        brightest = std::max(brightest, value);
    }
    CHECK(brightest - darkest < 0.04f);
}

TEST(open_water_beyond_a_shadow_is_sunlit) {
    // Water gets coarse shadow pages. Where a tower's shadow ends far out, one page also spans
    // water that nothing shades and that lies deeper along the sun's rays.
    TestMap map;
    const uint32_t water = map.material({0.3f, 0.3f, 0.3f}), rock = map.material({0.5f, 0.5f, 0.5f});
    map.materials[water].flags = bmap::kMaterialWater;
    map.materials[water].normalScale = 0.001f;
    floor(map, water, 8000);
    const float heights[] = {2300, 2600, 2900};
    for (int i = 0; i < 3; ++i) {
        const float y = float(i - 1) * 2000;
        map.box(rock, {-100, y - 100, -50}, {100, y + 100, heights[i]});
    }
    map.environment.waterHeight = 0;
    map.environment.sunDirection = normalize(Vec3{-1, 0, 1});
    map.environment.sunRadiance[0] = map.environment.sunRadiance[1] = map.environment.sunRadiance[2] = 1.6f;
    load(map);
    const auto waterAt = [](float x, float y) { return center(lookAt({x + 1, y, 500}, {x, y, 0})).x; };
    const float open = waterAt(-2000, 1000);
    CHECK_NEAR(open, 0.3f * 1.6f * std::sqrt(0.5f) * 0.96f, 0.02f);
    for (int i = 0; i < 3; ++i) {
        const float y = float(i - 1) * 2000, end = heights[i] + 100;
        CHECK(waterAt(end - 60, y) < 0.3f * open);
        for (float x = end + 60; x < end + 1500; x += 60) CHECK_NEAR(waterAt(x, y), open, 0.01f);
    }
}

TEST(shadow_edge_widens_with_the_distance_to_what_casts_it) {
    // Width in units of the floor between dark and lit. Leaving out the outer tenths keeps about 0.6 of it.
    const auto penumbra = [](float wallHeight) {
        TestMap map;
        const uint32_t grey = map.material({0.5f, 0.5f, 0.5f});
        floor(map, grey, 2000);
        map.box(grey, {-64, -500, 0}, {0, 500, wallHeight});
        map.environment.sunDirection = normalize(Vec3{-1, 0, 1});
        map.environment.sunAngularRadius = 0.02f;
        map.environment.sunRadiance[0] = map.environment.sunRadiance[1] = map.environment.sunRadiance[2] = 0.9f;
        load(map);
        constexpr uint32_t kPixels = 512;
        Shot shot = lookAt({wallHeight, 0, 200}, {wallHeight, 1e-3f, 0});  // image columns run along x
        const Image image = render(shot, kPixels);
        int partial = 0;
        for (uint32_t x = 0; x < kPixels; ++x) partial += image.at(x, kPixels / 2).x > 0.1f * kSunlit && image.at(x, kPixels / 2).x < 0.9f * kSunlit;
        return float(partial) * 2 * 200 * std::tan(shot.view.fovY * float(M_PI) / 360) / kPixels;
    };
    // The sun is 0.04 rad wide. Along the ray the edge is sqrt 2 wall heights away, and the floor
    // stretches the penumbra by sqrt 2 again.
    CHECK_NEAR(penumbra(80), 0.6f * 0.04f * 2 * 80, 2);
    CHECK_NEAR(penumbra(240), 0.6f * 0.04f * 2 * 240, 5);
}

// ---- Sky and reflections ----

namespace {
// A different grey for every direction, inside the part of the tone curve that changes nothing.
float compassGrey(Vec3 d) { return 0.32f + 0.08f * d.x + 0.04f * d.y + 0.03f * d.z; }
Vec3 compassSky(Vec3 d) { return Vec3{1, 1, 1} * compassGrey(d); }
const Vec3 kDirections[] = {{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0.6f, 0, 0.8f}, {0, 0.6f, 0.8f}, {0.48f, -0.64f, 0.6f}, {-0.6f, 0, -0.8f}};
}  // namespace

TEST(sky_lies_in_the_direction_bmap_h_gives) {
    TestMap map;
    map.quad(map.material({}), {0, 0, -5000}, kX, kY);
    map.sky(compassSky);
    load(map);
    for (const Vec3 direction : kDirections) CHECK_GREY(center(lookAt({}, direction)), compassGrey(direction), 0.01f);
}

TEST(sun_disc_stands_where_the_sun_is) {
    TestMap map;
    map.quad(map.material({}), {0, 0, -5000}, kX, kY);
    map.environment.sunDirection = normalize(Vec3{1, 2, 1});
    map.environment.sunRadiance[0] = map.environment.sunRadiance[1] = map.environment.sunRadiance[2] = 1;
    load(map);
    Shot shot = lookAt({}, map.environment.sunDirection);
    shot.view.fovY = 5;
    const Image image = render(shot);
    CHECK(image.at(kSize / 2, kSize / 2).x > 0.9f);
    // The radius is 0.0046 rad, or 6.7 of these pixels.
    CHECK(image.at(kSize / 2 + 5, kSize / 2).x > 0.9f);
    CHECK(image.at(kSize / 2 + 9, kSize / 2).x < 0.01f);
    CHECK(image.at(kSize / 2, kSize / 2 - 9).x < 0.01f);
}

TEST(metal_mirrors_the_sky_without_a_probe) {
    TestMap map;
    const uint32_t mirror = map.material({1, 1, 1});
    map.materials[mirror].roughness = 0;
    map.materials[mirror].metallic = 1;
    floor(map, mirror);
    map.sky(compassSky);
    load(map);
    for (const Vec3 direction : {Vec3{0.8f, 0, 0.6f}, Vec3{0, 0.8f, 0.6f}, Vec3{-0.8f, 0, 0.6f}}) {
        const Vec3 eye{-direction.x * 100, -direction.y * 100, direction.z * 100};
        CHECK_GREY(center(lookAt(eye, {})), compassGrey(direction), 0.02f);
    }
}

TEST(probe_reflections_line_up_with_the_room) {
    TestMap map;
    const float walls[6] = {0.24f, 0.28f, 0.32f, 0.36f, 0.40f, 0.44f};
    std::array<uint32_t, 6> sides{};
    for (int i = 0; i < 6; ++i) sides[size_t(i)] = map.material({}, Vec3{1, 1, 1} * walls[i]);
    map.box(sides, {-200, -300, 0}, {400, 300, 300}, true);
    const uint32_t mirror = map.material({1, 1, 1});
    map.materials[mirror].roughness = 0;
    map.materials[mirror].metallic = 1;
    map.quad(mirror, {-150, -250, 10}, kX * 500, kY * 500);
    map.probe({0, 0, 150}, {-200, -300, 0}, {400, 300, 300});
    load(map);
    const Vec3 spot{250, 200, 10};  // far from the probe, so only parallax correction gets it right
    const auto mirrored = [&](Vec3 towards) {
        const Vec3 d = normalize(towards - spot);
        return center(lookAt(spot + Vec3{-d.x, -d.y, d.z} * 90, spot));
    };
    CHECK_GREY(mirrored({400, 200, 100}), walls[0], 0.02f);
    CHECK_GREY(mirrored({-200, 200, 200}), walls[1], 0.02f);
    CHECK_GREY(mirrored({250, 300, 100}), walls[2], 0.02f);
    CHECK_GREY(mirrored({250, -300, 200}), walls[3], 0.02f);
    CHECK_GREY(mirrored({250, 180, 300}), walls[4], 0.02f);
}

// ---- Water, glass and the ghost ----

TEST(still_water_mirrors_the_wall_behind_it) {
    TestMap map;
    map.quad(map.material({}, {0.9f, 0.9f, 0.9f}), {1000, 3000, 0}, kY * -6000, {0, 0, 400});  // glows
    const uint32_t water = map.material({0, 0, 0});
    map.materials[water].flags = bmap::kMaterialWater;
    map.materials[water].roughness = 0.02f;
    map.materials[water].normalScale = 0.001f;
    floor(map, water, 3000);
    map.environment.waterHeight = 0;
    load(map);
    // Seen at 80 degrees from the vertical, water reflects 39% of the light (Schlick).
    const float height = 1000 / std::tan(80 * float(M_PI) / 180);
    CHECK_GREY(center(lookAt({-1000, 0, height}, {})), 0.35f, 0.05f);
    CHECK(center(lookAt({-1000, 0, height * 3}, {})).x < 0.03f);  // the reflected ray passes over the wall
}

TEST(water_hides_what_lies_deep) {
    TestMap map;
    const uint32_t lamp = map.material({}, {0.9f, 0.9f, 0.9f}), water = map.material({0, 0, 0});
    map.quad(lamp, {-400, -400, -30}, kX * 400, kY * 800);
    map.quad(lamp, {0, -400, -600}, kX * 400, kY * 800);
    map.materials[water].flags = bmap::kMaterialWater;
    map.materials[water].normalScale = 0.001f;
    floor(map, water, 3000);
    map.environment.waterHeight = 0;
    load(map);
    const float shallow = center(lookAt({-200, 0, 300}, {-200, 1, 0})).x, deep = center(lookAt({200, 0, 300}, {200, 1, 0})).x;
    CHECK(shallow > 0.3f);
    CHECK(deep < 0.1f * shallow);
}

TEST(glass_tints_what_is_behind_it) {
    TestMap map;
    map.quad(map.material({}, {0.45f, 0.45f, 0.45f}), {100, 400, -400}, kY * -800, {0, 0, 800});
    const auto pane = [&](Vec3 tint, float y) {
        const uint32_t glass = map.material(tint);
        map.materials[glass].baseColor[3] = 0;
        map.materials[glass].roughness = 0.03f;
        map.materials[glass].flags = bmap::kMaterialGlass;
        map.quad(glass, {0, y + 50, -50}, kY * -100, {0, 0, 100});
    };
    pane({1, 1, 1}, 0);
    pane({0.2f, 1, 1}, 200);
    load(map);
    const simd_float3 clear = center(lookAt({-100, 0, 0}, {})), tinted = center(lookAt({-100, 200, 0}, {0, 200, 0}));
    CHECK_GREY(clear, 0.45f * 0.96f, 0.01f);  // 4% is reflected
    CHECK(tinted.x < 0.6f * clear.x);
    CHECK_NEAR(tinted.z, clear.z, 0.02f);
}

// ---- What only maps from other games use ----

// A wall that looks towards -x.
std::span<bmap::Vertex> wall(TestMap& map, uint32_t material, float x, float halfSize = 400) {
    return map.quad(material, {x, halfSize, -halfSize}, kY * (-2 * halfSize), {0, 0, 2 * halfSize});
}
const auto fromFront = [](float y) { return lookAt({-100, y, 0}, {0, y, 0}); };

TEST(cutouts_show_what_is_behind_their_holes) {
    TestMap map;
    wall(map, map.material({}, {0.45f, 0.45f, 0.45f}), 100);
    const uint32_t fence = map.material({1, 1, 1}, {0.3f, 0.3f, 0.3f});
    map.materials[fence].flags = bmap::kMaterialCutout;
    map.materials[fence].baseColorTexture = map.texture("fence.png", 16, [](uint32_t x, uint32_t) { return std::array<uint8_t, 4>{0, 0, 0, uint8_t(x < 8 ? 255 : 0)}; }, false);
    wall(map, fence, 0, 50);
    load(map);
    CHECK_GREY(center(fromFront(25)), 0.3f, 0.01f);
    CHECK_GREY(center(fromFront(-25)), 0.45f, 0.01f);
}

TEST(paint_hides_by_its_alpha_and_adds_its_glow) {
    TestMap map;
    wall(map, map.material({}, {0.4f, 0.4f, 0.4f}), 100);
    const uint32_t paint = map.material({0.5f, 0.5f, 0.5f}, {0.05f, 0.05f, 0.05f});
    map.materials[paint].baseColor[3] = 0.5f;
    map.materials[paint].flags = bmap::kMaterialPaint;
    wall(map, paint, 0);
    map.lightmap({Vec3{0.6f, 0.6f, 0.6f}, Vec3{0.6f, 0.6f, 0.6f}, Vec3{0.6f, 0.6f, 0.6f}});
    load(map);
    CHECK_GREY(center(fromFront(0)), 0.5f * 0.5f * 0.6f + 0.5f * 0.4f + 0.05f, 0.01f);
}

TEST(vertex_light_stands_for_the_lightmap) {
    TestMap map;
    const uint32_t prop = map.material({1, 1, 1});
    map.materials[prop].flags = bmap::kMaterialVertexLight;
    // Rgb9e5Float: 205, 154 and 102 times 2^(15 - 24).
    for (bmap::Vertex& v : wall(map, prop, 0)) v.lightmapUv[0] = std::bit_cast<float>(205u | 154u << 9 | 102u << 18 | 15u << 27);
    map.lightmap({Vec3{0.9f, 0.9f, 0.9f}, Vec3{0.9f, 0.9f, 0.9f}, Vec3{0.9f, 0.9f, 0.9f}});
    load(map);
    CHECK_COLOR(center(fromFront(0)), displayP3(simd_float3{205 / 512.0f, 154 / 512.0f, 102 / 512.0f}), 0.01f);
}

TEST(two_layers_mix_by_the_share_in_the_tangent) {
    TestMap map;
    const uint32_t ground = map.material({1, 1, 1}, {0.25f, 0.25f, 0.25f});
    map.materials[ground].flags = bmap::kMaterialTwoLayers;
    map.materials[ground].baseColorTexture = map.texture("snow.png", {188, 188, 188, 255}, false);  // linear 0.503
    map.materials[ground].emissiveTexture = map.texture("rock.png", {0, 0, 0, 255}, false);
    for (const float share : {0.0f, 0.25f, 1.0f}) {
        const float y = share * 2000;
        for (bmap::Vertex& v : map.quad(ground, {0, y + 100, -100}, kY * -200, {0, 0, 200})) v.tangent[3] = 1 + share;
    }
    map.lightmap({Vec3{0.4f, 0.4f, 0.4f}, Vec3{0.4f, 0.4f, 0.4f}, Vec3{0.4f, 0.4f, 0.4f}});
    load(map);
    for (const float share : {0.0f, 0.25f, 1.0f}) CHECK_GREY(center(fromFront(share * 2000)), 0.25f + 0.4f * 0.503f * (1 - share), 0.01f);
}

TEST(a_pool_ends_with_its_surface) {
    for (const bool pool : {false, true}) {
        TestMap map;
        const uint32_t water = map.material({0, 0, 0});
        map.materials[water].flags = bmap::kMaterialWater | (pool ? bmap::kMaterialPool : 0);
        map.materials[water].normalScale = 0.001f;
        floor(map, water, 100);
        map.sky([](Vec3) { return Vec3{0.3f, 0.3f, 0.3f}; });
        map.environment.waterHeight = 0;
        load(map);
        const float beyond = center(lookAt({0, 0, 300}, {600, 0, 0})).x;
        if (pool) CHECK_NEAR(beyond, 0.3f, 0.01f);
        else CHECK(beyond < 0.15f);
    }
}

TEST(what_a_place_cannot_see_is_not_drawn) {
    TestMap map;
    wall(map, map.material({}, {0.4f, 0.4f, 0.4f}), 100);
    wall(map, map.material({}, {0.2f, 0.2f, 0.2f}), 200);
    map.nodes = {{.plane = {.n = {1, 0, 0}, .d = 0}, .child = {-1, -2}}};  // cluster 0 lies at x < 0, and nothing is known elsewhere
    map.seen = {0b10};
    load(map);
    CHECK_GREY(center(lookAt({-50, 0, 0}, {})), 0.2f, kTolerance);
    CHECK_GREY(center(lookAt({50, 0, 0}, {100, 0, 0})), 0.4f, kTolerance);
}

TEST(ghost_shows_only_when_asked_and_hides_behind_walls) {
    TestMap map;
    map.quad(map.material({}, {0.2f, 0.2f, 0.2f}), {600, 800, -400}, kY * -1600, {0, 0, 800});
    map.box(map.material({}), {300, 100, -200}, {310, 400, 200});
    load(map);
    const auto change = [](Vec3 feet, float opacity) {
        Shot shot = lookAt({0, feet.y, 31}, {1, feet.y, 31});
        const Image before = render(shot);
        shot.ghost = {.origin = feet, .yaw = 90, .opacity = opacity};
        const Image after = render(shot);
        float most = 0;
        for (size_t i = 0; i < before.pixels.size(); ++i) most = std::max(most, simd_reduce_max(simd_abs(after.pixels[i].xyz - before.pixels[i].xyz)));
        return most;
    };
    CHECK(change({200, 0, 0}, 1) > 0.2f);
    CHECK(change({200, 0, 0}, 0) == 0);
    CHECK(change({400, 250, 0}, 1) < 0.004f);  // behind the wall
}

// ---- Overlay ----

TEST(overlay_draws_rounded_rectangles_and_glyphs) {
    TestMap map;
    floor(map, map.material({}, {0.3f, 0.3f, 0.3f}));
    load(map);
    MTLTextureDescriptor* descriptor = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatR8Unorm width:2 height:1 mipmapped:NO];
    descriptor.storageMode = MTLStorageModeShared;
    id<MTLTexture> atlas = [device() newTextureWithDescriptor:descriptor];
    const uint8_t coverage[2] = {255, 0};
    [atlas replaceRegion:MTLRegionMake2D(0, 0, 2, 1) mipmapLevel:0 withBytes:coverage bytesPerRow:2];

    const std::vector<OverlayQuad> quads = {
        {.rect = {10, 20, 40, 20}, .color = {0.8f, 0.6f, 0.4f, 1}, .cornerRadius = 8},
        {.rect = {70, 20, 20, 20}, .color = {0.25f, 0.25f, 0.25f, 0.5f}},
        {.rect = {10, 80, 40, 20}, .uv = {0, 0, 1, 1}, .color = {1, 1, 1, 1}, .textured = 1},
    };
    Shot shot = lookAt({0, 0, 160}, {0.01f, 0, 0});
    const Image before = render(shot);
    shot.overlay = {quads, atlas};
    const Image image = render(shot);
    const auto unchanged = [&](uint32_t x, uint32_t y) { return simd_reduce_max(simd_abs(image.at(x, y) - before.at(x, y))) < 1e-4f; };
    CHECK_COLOR(image.at(30, 30), (simd_float3{0.8f, 0.6f, 0.4f}), 1e-3f);
    CHECK_COLOR(image.at(10, 30), (simd_float3{0.8f, 0.6f, 0.4f}), 1e-3f);  // first pixel inside
    CHECK_COLOR(image.at(49, 30), (simd_float3{0.8f, 0.6f, 0.4f}), 1e-3f);  // last pixel inside
    CHECK(unchanged(9, 30) && unchanged(50, 30) && unchanged(30, 19) && unchanged(30, 40));
    CHECK(unchanged(10, 20));  // the corner is cut off
    CHECK_COLOR(image.at(80, 30), 0.25f + 0.5f * before.at(80, 30), 1e-3f);
    CHECK_GREY(image.at(12, 90), 1, 1e-3f);
    CHECK(unchanged(48, 90));
}

// ---- Behaviour around frames and maps ----

TEST(draws_black_and_the_overlay_without_a_map) {
    const std::unique_ptr<Renderer> empty = newRenderer();
    const std::vector<OverlayQuad> quads = {{.rect = {10, 10, 20, 20}, .color = {0.5f, 0.5f, 0.5f, 1}}};
    Shot shot;
    shot.overlay.quads = quads;
    std::string error;
    const Image image = renderImage(*empty, device(), kSize, kSize, shot, error);
    CHECK(!image.pixels.empty());
    if (image.pixels.empty()) return;
    CHECK_GREY(image.at(20, 20), 0.5f, 1e-3f);
    CHECK_GREY(image.at(100, 100), 0, 1e-3f);
}

TEST(broken_maps_give_an_error_and_keep_the_old_one) {
    TestMap good;
    floor(good, good.material({}, {0.3f, 0.3f, 0.3f}));
    load(good);

    const auto refuses = [](const std::string& path) {
        std::string error;
        const bool loaded = renderer().loadMap(path, error);
        if (loaded || error.empty()) test::report(__FILE__, __LINE__, "accepted or gave no reason for " + path);
        CHECK_GREY(center(lookAt(kAbove, {})), 0.3f, kTolerance);
    };
    const auto other = [](TestMap& map) { floor(map, map.material({}, {0.45f, 0.45f, 0.45f})); };

    refuses((good.folder() / "missing.bmap").string());
    {
        TestMap map;
        other(map);
        const std::string path = map.write();
        std::filesystem::resize_file(path, std::filesystem::file_size(path) / 2);
        refuses(path);
    }
    {
        TestMap map;
        other(map);
        const std::string path = map.write();
        std::fstream(path, std::ios::binary | std::ios::in | std::ios::out).write("JUNK", 4);
        refuses(path);
    }
    {
        TestMap map;
        other(map);
        map.materials[0].baseColorTexture = 99;
        refuses(map.write());
    }
    {
        TestMap map;
        other(map);
        std::filesystem::remove(map.folder() / "sky.rgba16f");
        refuses(map.write());
    }
    {
        TestMap map;
        other(map);
        map.materials[0].baseColorTexture = map.texture("damaged.png", {128, 128, 128, 255}, false);
        std::filesystem::resize_file(map.folder() / "damaged.png", 20);
        refuses(map.write());
    }
    const bmap::Node split{.plane = {.n = {1, 0, 0}, .d = 0}, .child = {-1, -2}};
    const auto refusesVisibility = [&](std::vector<bmap::Node> nodes, std::vector<uint32_t> seen) {
        TestMap map;
        other(map);
        map.nodes = std::move(nodes);
        map.seen = std::move(seen);
        refuses(map.write());
    };
    refusesVisibility({split}, {});
    refusesVisibility({}, {1});
    refusesVisibility({{split.plane, {0, -1}}}, {1});   // goes in circles
    refusesVisibility({{split.plane, {1, -1}}}, {1});   // no such node
    refusesVisibility({{split.plane, {-1, -3}}}, {1});  // no such cluster
}

TEST(loading_maps_again_does_not_grow_memory) {
    TestMap map;
    const uint32_t painted = map.material({1, 1, 1});
    map.materials[painted].baseColorTexture = map.texture("paint.png", {188, 188, 188, 255}, false);
    map.materials[painted].normalTexture = map.texture("bumps.png", {128, 128, 255, 255}, true);
    sunnyWall(map, 64);
    map.probe({0, 0, 400}, {-1000, -1000, 0}, {1000, 1000, 1000});
    load(map);
    center(lookAt(kAbove, {}));
    const size_t before = device().currentAllocatedSize;
    for (int i = 0; i < 5; ++i) {
        load(map);
        center(lookAt(kAbove, {}));
    }
    const size_t after = device().currentAllocatedSize;
    CHECK(after < before + (size_t(8) << 20));
}

TEST(overlapping_frames_do_not_disturb_each_other) {
    TestMap map;
    map.quad(map.material({}), {0, 0, -5000}, kX, kY);
    map.sky(compassSky);
    load(map);
    dynamic_cast<Diagnostics&>(renderer()).setAdaptation(false);
    constexpr int kFrames = 24;
    std::vector<id<MTLTexture>> targets;
    for (int i = 0; i < kFrames; ++i) targets.push_back(newOffscreenTarget(device(), kSize, kSize, MTLStorageModeShared));
    const auto direction = [](int i) { return kDirections[size_t(i) % std::size(kDirections)]; };
    for (int i = 0; i < kFrames; ++i) {
        const float shade = float(i) / kFrames;
        const OverlayQuad quad = {.rect = {0, 0, 16, 16}, .color = {shade, shade, shade, 1}};
        const Shot shot = lookAt({}, direction(i));
        renderer().draw(targets[size_t(i)], nil, shot.view, {}, {{&quad, 1}, nil}, shot.settings, nullptr);
    }
    renderer().waitIdle();
    for (int i = 0; i < kFrames; ++i) {
        std::vector<simd_half4> pixels(kSize * kSize);
        [targets[size_t(i)] getBytes:pixels.data() bytesPerRow:kSize * sizeof(simd_half4) fromRegion:MTLRegionMake2D(0, 0, kSize, kSize) mipmapLevel:0];
        CHECK_NEAR(simd_float(pixels[8 * kSize + 8]).x, float(i) / kFrames, 1e-3f);
        CHECK_NEAR(simd_float(pixels[kSize / 2 * kSize + kSize / 2]).x, compassGrey(direction(i)), 0.01f);
    }
}

TEST(output_size_can_change_between_frames) {
    TestMap map;
    floor(map, map.material({}, {0.3f, 0.3f, 0.3f}));
    load(map);
    for (const uint32_t size : {64u, 300u, 33u, 128u}) {
        const Image image = render(lookAt(kAbove, {}), size);
        CHECK_GREY(image.at(size / 2, size / 2), 0.3f, kTolerance);
    }
}

// ---- A picture of another size than the output ----

TEST(a_placed_picture_has_black_bars_and_keeps_its_pixels) {
    TestMap map;
    map.quad(map.material({}), {0, 0, -5000}, kX, kY);
    map.sky(compassSky);
    load(map);
    Shot shot = lookAt({}, normalize(Vec3{1, 0.3f, 0.2f}));
    const Image direct = render(shot, 64);
    const std::vector<OverlayQuad> quads = {{.rect = {2, 60, 20, 8}, .color = {0.8f, 0.6f, 0.4f, 1}}};
    shot.overlay.quads = quads;
    shot.settings.placement = {.width = 64, .height = 64, .x = 40, .y = 60, .shownWidth = 64, .shownHeight = 64};
    const Image placed = render(shot);
    float worst = 0;
    for (uint32_t y = 0; y < 64; ++y)
        for (uint32_t x = 0; x < 64; ++x) worst = std::max(worst, simd_reduce_max(simd_abs(placed.at(40 + x, 60 + y) - direct.at(x, y))));
    CHECK(worst < 2e-3f);
    CHECK_GREY(placed.at(39, 90), 0, 1e-6f);
    CHECK_GREY(placed.at(104, 90), 0, 1e-6f);
    CHECK_GREY(placed.at(70, 59), 0, 1e-6f);
    CHECK_GREY(placed.at(70, 124), 0, 1e-6f);
    CHECK_COLOR(placed.at(10, 64), (simd_float3{0.8f, 0.6f, 0.4f}), 1e-3f);  // the overlay is measured on the output
}

TEST(a_stretched_picture_makes_things_wider) {
    TestMap map;
    map.quad(map.material({}), {0, 0, -5000}, kX, kY);
    map.environment.sunDirection = normalize(Vec3{1, 2, 1});
    map.environment.sunRadiance[0] = map.environment.sunRadiance[1] = map.environment.sunRadiance[2] = 1;
    load(map);
    Shot shot = lookAt({}, map.environment.sunDirection);
    shot.view.fovY = 5;
    shot.settings.placement = {.width = 64, .height = 128, .shownWidth = kSize, .shownHeight = kSize};
    const Image image = render(shot);
    // The disc has a radius of 6.7 pixels, and twice that across.
    CHECK(image.at(kSize / 2, kSize / 2 + 5).x > 0.9f && image.at(kSize / 2, kSize / 2 + 9).x < 0.01f);
    CHECK(image.at(kSize / 2 + 11, kSize / 2).x > 0.9f && image.at(kSize / 2 + 17, kSize / 2).x < 0.01f);
}

TEST(a_scaled_edge_is_sharp_and_has_no_halo) {
    TestMap map;
    map.quad(map.material({}, {0.05f, 0.05f, 0.05f}), {-400, -400, 0}, kX * 400, kY * 800);
    map.quad(map.material({}, {0.4f, 0.4f, 0.4f}), {0, -400, 0}, kX * 400, kY * 800);
    load(map);
    Shot shot = lookAt({0, 0, 100}, {0.01f, 0, 0});
    shot.view.yaw = 90;
    const Image direct = render(shot);
    shot.settings.placement = {.width = 80, .height = 80, .shownWidth = kSize, .shownHeight = kSize};
    const Image scaled = render(shot);
    const float dark = direct.at(40, 64).x, bright = direct.at(88, 64).x;
    CHECK(bright > 4 * dark);
    int between = 0;
    for (uint32_t x = 40; x < 88; ++x) {
        const float value = scaled.at(x, 64).x;
        CHECK(value > dark - 0.01f && value < bright + 0.01f);
        between += value > dark + 0.1f * (bright - dark) && value < bright - 0.1f * (bright - dark);
    }
    CHECK(between <= 3);
}

TEST(exposure_opens_in_the_dark_and_never_dims) {
    TestMap map;
    map.quad(map.material({}, {0.02f, 0.02f, 0.02f}), {-4000, -4000, 0}, kX * 8000, kY * 8000);
    map.quad(map.material({}, {0.45f, 0.45f, 0.45f}), {-4000, 16000, 0}, kX * 8000, kY * 8000);
    load(map);
    const auto with = [](Vec3 at, bool adapt) {
        Shot shot = lookAt(at + kAbove, at);
        shot.adapt = adapt;
        return center(shot).x;
    };
    CHECK(with({}, true) > 1.5f * with({}, false));
    CHECK_NEAR(with({0, 20000, 0}, true), with({0, 20000, 0}, false), 1e-3f);
    const float opened = with({}, true), dark = with({}, false);
    map.environment.steadiness = 1;
    load(map);
    CHECK_NEAR(with({}, true), dark, 1e-3f);
    map.environment.steadiness = 0.5f;
    load(map);
    CHECK(with({}, true) > 1.1f * dark && with({}, true) < 0.95f * opened);
}

// A material that only shines looks the same whatever light falls on it.
TEST(a_shining_material_takes_no_light) {
    TestMap map;
    const uint32_t sign = map.material({}, {0.4f, 0.1f, 0.2f});
    map.materials[sign].metallic = 1;
    map.quad(map.material({0.5f, 0.5f, 0.5f}), {-4000, -4000, 0}, kX * 8000, kY * 8000);
    map.quad(sign, {-64, -64, 1}, kX * 128, kY * 128);
    map.environment.sunRadiance[0] = map.environment.sunRadiance[1] = map.environment.sunRadiance[2] = 0.9f;
    load(map);
    const auto sunny = center(lookAt(kAbove, {}));
    map.environment.sunRadiance[0] = map.environment.sunRadiance[1] = map.environment.sunRadiance[2] = 0;
    load(map);
    const auto dark = center(lookAt(kAbove, {}));
    for (int c = 0; c < 3; ++c) CHECK_NEAR(sunny[c], dark[c], 2e-3f);
    CHECK(dark.x > 1.5f * dark.z && dark.z > 1.5f * dark.y);
}

// ---- Packed maps ----

namespace {

namespace fs = std::filesystem;

// A folder of packed maps that disappears with the object.
struct Shelf {
    fs::path folder;
    explicit Shelf(const TestMap& neighbour) : folder(neighbour.folder().string() + "-packed") {}
    Shelf(const Shelf&) = delete;
    ~Shelf() { fs::remove_all(folder); }

    std::string pack(TestMap& map, const std::string& name) const {
        map.write();
        std::string error;
        if (!packMap(device(), map.folder(), folder / "maps" / name, folder / "cache", error)) test::report(__FILE__, __LINE__, error);
        return (folder / "maps" / name / "map.bmap").string();
    }
    std::vector<fs::path> textures() const {
        std::vector<fs::path> files;
        for (const auto& entry : fs::directory_iterator(folder / "maps/textures")) files.push_back(entry.path());
        return files;
    }
};

uint8_t noise(uint32_t x, uint32_t y, uint32_t seed) {
    uint32_t n = x * 374761393u + y * 668265263u + seed * 2246822519u;
    n = (n ^ (n >> 13)) * 1274126177u;
    return uint8_t((n ^ (n >> 16)) & 255);
}

// Every use of a texture: a tiled room with bumps, uneven polish and a painted lamp, under a coloured sky.
void furnish(TestMap& map) {
    constexpr uint32_t kPicture = 256;
    const uint32_t tiles = map.material({1, 1, 1});
    bhop::bmap::Material material = map.materials[tiles];
    material.baseColorTexture = map.texture("tiles.png", kPicture, [](uint32_t x, uint32_t y) {
        const uint8_t grain = noise(x / 2, y / 2, 1) / 16;
        const bool grout = x % 64 < 4 || y % 64 < 4;
        return std::array<uint8_t, 4>{uint8_t((grout ? 60 : 150) + grain), uint8_t((grout ? 60 : 110 + x / 4) + grain), uint8_t((grout ? 70 : 90) + grain), 255};
    }, false);
    // Fine grooves on the left half, so that seen from afar it is rougher there.
    material.normalTexture = map.texture("bumps.png", kPicture, [](uint32_t x, uint32_t) {
        const double lean = x < kPicture / 2 ? 0.5 * std::sin(x * M_PI / 4) : 0;
        return std::array<uint8_t, 4>{uint8_t(std::lround(127.5 + 127.5 * lean)), 128, uint8_t(std::lround(127.5 + 127.5 * std::sqrt(1 - lean * lean))), 255};
    }, true);
    material.ormTexture = map.texture("polish.png", kPicture, [](uint32_t x, uint32_t y) {
        return std::array<uint8_t, 4>{255, uint8_t(60 + 30 * (y / 64) + noise(x / 4, y / 4, 2) / 16), 0, 255};
    }, true);
    map.materials[tiles] = material;
    const uint32_t lamp = map.material({}, {1, 1, 1});
    map.materials[lamp].emissiveTexture = map.texture("lamp.png", kPicture, [](uint32_t x, uint32_t y) {
        return std::array<uint8_t, 4>{uint8_t(x / 2), uint8_t(y / 2), 60, 255};
    }, false);
    const uint32_t metal = map.material({0.9f, 0.9f, 0.9f});
    map.materials[metal].normalTexture = material.normalTexture;
    map.materials[metal].roughness = 0.35f;
    map.materials[metal].metallic = 1;
    floor(map, metal);
    map.quad(tiles, {-400, 400, 0}, kX * 800, {0, 0, 400});
    map.quad(lamp, {-100, 399, 100}, kX * 200, {0, 0, 200});
    map.lightmap({Vec3{0.3f, 0.25f, 0.2f}, Vec3{0.1f, 0.15f, 0.2f}, Vec3{0.2f, 0.3f, 0.1f}});
    map.environment.sunDirection = normalize(Vec3{-1, -2, 3});
    map.environment.sunRadiance[0] = map.environment.sunRadiance[1] = map.environment.sunRadiance[2] = 0.6f;
    // Blocks of this tiny sky are 22 degrees wide. They hold colours on one line well.
    map.sky([](Vec3 direction) { return Vec3{0.3f, 0.35f, 0.45f} * (1 + 0.5f * dot(direction, normalize(Vec3{1, 2, 3}))); });
}

struct RoomView {
    Shot shot;
    uint32_t size;
};
const RoomView kRoomViews[] = {
    {lookAt({0, -200, 100}, {0, 400, 100}), 512},    // the wall from nearby
    {lookAt({0, -900, 300}, {0, 400, 100}), 512},
    {lookAt({-150, 600, 900}, {-450, 0, 0}), 512},   // the sun in the grooves of the floor
    {lookAt({0, 0, 100}, {200, -300, 300}), 512},    // the sky
    {lookAt({0, 0, 100}, {200, -300, 300}), 8},      // its small mips
};

std::vector<Image> renderRoom(const std::string& path) {
    std::string error;
    if (!renderer().loadMap(path, error)) test::report(__FILE__, __LINE__, error);
    std::vector<Image> images;
    for (const RoomView& view : kRoomViews) images.push_back(render(view.shot, view.size));
    return images;
}

void refusesPacked(const std::string& path, const std::string& damage) {
    std::string error;
    if (renderer().loadMap(path, error) || error.empty()) test::report(__FILE__, __LINE__, "accepted or gave no reason for " + damage);
}

std::vector<char> contents(const fs::path& path) {
    std::ifstream file(path, std::ios::binary);
    return {std::istreambuf_iterator<char>(file), {}};
}
void overwrite(const fs::path& path, const std::vector<char>& bytes) {
    std::ofstream(path, std::ios::binary | std::ios::trunc).write(bytes.data(), std::streamsize(bytes.size()));
}

}  // namespace

TEST(packed_map_looks_like_the_built_one) {
    TestMap map;
    furnish(map);
    const Shelf shelf(map);
    const std::vector<Image> packed = renderRoom(shelf.pack(map, "room")), built = renderRoom(map.write());
    for (size_t view = 0; view < built.size(); ++view) {
        double sum = 0, worst = 0;
        for (size_t i = 0; i < built[view].pixels.size(); ++i) {
            const double difference = simd_reduce_max(simd_abs((built[view].pixels[i] - packed[view].pixels[i]).xyz));
            sum += difference;
            worst = std::max(worst, difference);
        }
        const double mean = sum / double(built[view].pixels.size());
        std::printf("view %zu mean %.5f worst %.4f\n", view, mean, worst);
        CHECK(mean < 0.003);
        CHECK(worst < 0.1);  // at the edge of the sun's reflection. Elsewhere 0.02
    }
}

TEST(predicted_texels_come_back_unchanged) {
    // Neighbours that are alike, and any words at all: every exponent, the highest mantissas and zero.
    std::vector<uint32_t> texels;
    uint32_t random = 1;
    for (uint32_t i = 0; i < 4000; ++i) {
        random = random * 1664525u + 1013904223u;
        texels.push_back(i % 200 < 100 ? 0x7C000000u + (i % 100) * 0x00040201u : random);
    }
    texels[7] = 0xFFFFFFFFu;
    texels[8] = 0;
    for (const size_t width : {size_t(1), size_t(100), size_t(4096)}) {
        std::vector<uint8_t> planes(texels.size() * 4);
        std::vector<uint32_t> back(texels.size());
        bhop::predictTexels(texels.data(), texels.size(), width, planes.data());
        bhop::restoreTexels(planes.data(), planes.size() / 4, width, back.data());
        CHECK(back == texels);
    }
}

TEST(maps_share_their_packed_textures) {
    TestMap first, second;
    furnish(first);
    furnish(second);
    const Shelf shelf(first);
    shelf.pack(first, "first");
    const size_t count = shelf.textures().size();
    CHECK(count == 7);  // two of them hold roughness: the metal has bumps but no such texture of its own
    shelf.pack(second, "second");
    CHECK(shelf.textures().size() == count);

    // What only the second map uses goes with it.
    second.materials[0].baseColorTexture = second.texture("paint.png", {9, 9, 9, 255}, false);
    shelf.pack(second, "second");
    CHECK(shelf.textures().size() == count + 1);
    fs::remove_all(shelf.folder / "maps/second");
    const std::string path = shelf.pack(first, "first");
    CHECK(shelf.textures().size() == count);
    std::string error;
    CHECK(renderer().loadMap(path, error));
}

TEST(packing_an_unchanged_map_again_leaves_its_files_alone) {
    TestMap map;
    furnish(map);
    std::ofstream(map.folder() / "route.txt") << "start";
    std::ofstream(map.folder() / "old.txt") << "old";
    const Shelf shelf(map);
    const fs::path folder = fs::path(shelf.pack(map, "room")).parent_path();
    CHECK(contents(folder / "route.txt").size() == 5 && fs::exists(folder / "old.txt"));
    std::ofstream(folder / "thumbnail.png") << "drawn by the app";
    const auto long_ago = fs::file_time_type::clock::now() - std::chrono::hours(24);
    fs::last_write_time(folder / "map.bmap", long_ago);
    fs::remove(map.folder() / "old.txt");
    shelf.pack(map, "room");
    CHECK(fs::last_write_time(folder / "map.bmap") == long_ago);
    CHECK(fs::exists(folder / "thumbnail.png") && !fs::exists(folder / "old.txt"));

    std::string error;
    CHECK(!packMap(device(), folder, shelf.folder / "maps/again", shelf.folder / "cache", error) && !error.empty());
}

TEST(damaged_packed_textures_are_refused) {
    TestMap map;
    furnish(map);
    const Shelf shelf(map);
    const std::string path = shelf.pack(map, "room");
    std::string error;
    CHECK(renderer().loadMap(path, error));
    for (const fs::path& file : shelf.textures()) {
        const std::vector<char> good = contents(file);
        const std::string name = file.filename().string();
        for (const size_t length : {size_t(0), size_t(10), sizeof(bhop::bmap::PackedHeader), good.size() / 2, good.size() - 1}) {
            overwrite(file, {good.begin(), good.begin() + long(length)});
            refusesPacked(path, name + " cut to " + std::to_string(length));
        }
        fs::remove(file);
        refusesPacked(path, "a missing " + name);
        const size_t head = sizeof(bhop::bmap::PackedHeader) + sizeof(bhop::bmap::PackedChunk);
        for (size_t i = 0; i < good.size(); i += i < head ? 1 : good.size() / 8) {
            std::vector<char> bad = good;
            bad[i] = char(bad[i] ^ 1);
            overwrite(file, bad);
            refusesPacked(path, name + " with a wrong byte at " + std::to_string(i));
        }
        // A file that was made to look right.
        std::vector<char> forged = good;
        bhop::bmap::PackedHeader header;
        std::memcpy(&header, good.data(), sizeof(header));
        std::vector<bhop::bmap::PackedChunk> chunks(header.chunkCount);
        std::memcpy(chunks.data(), good.data() + sizeof(header), chunks.size() * sizeof(chunks[0]));
        for (uint32_t bhop::bmap::PackedHeader::* field : {&bhop::bmap::PackedHeader::levels, &bhop::bmap::PackedHeader::blockSize, &bhop::bmap::PackedHeader::chunkCount}) {
            for (const uint32_t value : {0u, 2u, 0xffffffffu}) {
                bhop::bmap::PackedHeader wrong = header;
                wrong.*field = value;
                if (value == header.*field) continue;
                wrong.checksum = headChecksum(wrong, chunks);
                std::memcpy(forged.data(), &wrong, sizeof(wrong));
                overwrite(file, forged);
                refusesPacked(path, name + " with a forged header");
            }
        }
        overwrite(file, good);
    }
    CHECK(renderer().loadMap(path, error));
}

TEST(textures_outside_the_maps_are_refused) {
    TestMap map;
    const uint32_t painted = map.material({}, {1, 1, 1});
    floor(map, painted);
    const uint32_t paint = map.materials[painted].emissiveTexture = map.texture("paint.png", {188, 188, 188, 255}, false);
    const std::string folder = map.folder().filename().string();
    const auto loads = [&](const std::string& file) {
        std::snprintf(map.file(paint).file, sizeof(map.file(paint).file), "%s", file.c_str());
        std::string error;
        return renderer().loadMap(map.write(), error);
    };
    CHECK(loads("paint.png"));
    CHECK(loads("../" + folder + "/paint.png"));
    CHECK(!loads("../" + folder + "/../" + folder + "/paint.png"));
    CHECK(!loads("./../" + folder + "/paint.png"));
    CHECK(!loads("../../" + map.folder().parent_path().filename().string() + "/" + folder + "/paint.png"));
    std::snprintf(map.file(paint).file, sizeof(map.file(paint).file), "/etc/hosts");
    refusesPacked(map.write(), "an absolute path");
}
