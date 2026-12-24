#include "game/input.h"

#include "game/units.h"
#include "tests/check.h"

using namespace strafe;
using Kind = InputEvent::Kind;

namespace {
constexpr KeyCode kSpace = 0x31, kW = 0x0D, kA = 0x00, kD = 0x02, kR = 0x0F, kCtrl = 0x3B, kShift = 0x38;
InputEvent down(double t, KeyCode k) { return {.time = t, .kind = Kind::KeyDown, .key = k}; }
InputEvent up(double t, KeyCode k) { return {.time = t, .kind = Kind::KeyUp, .key = k}; }
InputEvent move(double t, float dx, float dy) { return {.time = t, .kind = Kind::MouseMove, .dx = dx, .dy = dy}; }
}  // namespace

TEST(sensitivity_uses_source_units) {
    CHECK_NEAR(degreesPerCount(1), 0.022, 1e-6);
    // 800 dpi at sensitivity 2: 360 / 0.044 = 8181.8 counts = 10.23 inches.
    CHECK_NEAR(centimetresPerTurn(2, 800), 25.98, 0.01);

    PlayerInput input;
    input.setLook(2.5f, false);
    input.push(move(0, 1000, 100));
    CHECK_NEAR(input.yaw(), -55, 1e-3);   // right turns clockwise, which is negative yaw
    CHECK_NEAR(input.pitch(), 5.5, 1e-3);  // towards the player looks down
    input.setLook(2.5f, true);
    CHECK_NEAR(input.pitch(), -5.5, 1e-3);
}

TEST(field_of_view_matches_source) {
    CHECK_NEAR(verticalFov(90), 73.74, 0.01);
    CHECK_NEAR(horizontalFov(90, 4.0f / 3), 90, 1e-3);
    CHECK_NEAR(horizontalFov(90, 16.0f / 9), 106.26, 0.01);  // known CS:S value
    CHECK_NEAR(horizontalFov(90, 16.0f / 10), 100.39, 0.01);
}

TEST(pitch_stops_at_straight_up_and_down) {
    PlayerInput input;
    input.setLook(3, false);
    input.push(move(0, 0, 100000));
    CHECK_NEAR(input.command(1).pitch, 89, 1e-4);
    input.push(move(1, 0, -10));  // must respond at once instead of unwinding the excess
    CHECK(input.command(2).pitch < 89);
}

TEST(tap_shorter_than_a_tick_counts_once) {
    PlayerInput input;
    input.push(down(0.001, kSpace));
    input.push(up(0.003, kSpace));
    CHECK(input.command(0.01).buttons == bhop::kJump);
    CHECK(input.command(0.02).buttons == 0);
}

TEST(wheel_notch_is_a_jump) {
    PlayerInput input;
    input.push(down(0.001, kWheelDown));
    input.push(up(0.001, kWheelDown));
    CHECK(input.command(0.01).buttons == bhop::kJump);
    CHECK(input.command(0.02).buttons == 0);
}

TEST(events_belong_to_the_tick_they_happened_in) {
    PlayerInput input;
    input.setLook(1, false);
    input.push(down(0.012, kA));
    input.push(move(0.012, -100, 0));
    const bhop::Command first = input.command(0.01);
    CHECK(first.side == 0);
    CHECK_NEAR(first.yaw, 0, 1e-6);
    CHECK_NEAR(input.yaw(), 2.2, 1e-4);  // but the picture already shows the turn
    const bhop::Command second = input.command(0.02);
    CHECK(second.side == -1);
    CHECK_NEAR(second.yaw, 2.2, 1e-4);
}

TEST(two_keys_on_one_action) {
    PlayerInput input;
    input.push(down(0, kCtrl));
    input.push(down(0, kShift));
    input.push(up(0, kCtrl));
    CHECK(input.command(0.01).buttons == bhop::kDuck);
    input.push(up(0.015, kShift));
    CHECK(input.command(0.02).buttons == 0);
}

TEST(opposite_keys_cancel) {
    PlayerInput input;
    input.push(down(0, kA));
    input.push(down(0, kD));
    CHECK(input.command(0.01).side == 0);
    input.push(up(0.015, kA));
    CHECK(input.command(0.02).side == 1);
}

TEST(other_actions_fire_once_per_press) {
    PlayerInput input;
    input.push(down(0, kR));
    input.push(down(0.001, kR));  // key repeat
    input.command(0.01);
    CHECK(input.takePresses() == std::vector{Action::Restart});
    input.command(0.02);
    CHECK(input.takePresses().empty());
}

TEST(losing_focus_releases_keys) {
    PlayerInput input;
    input.push(down(0, kW));
    CHECK(input.command(0.01).forward == 1);
    input.releaseAll();
    CHECK(input.command(0.02).forward == 0);
}

TEST(binding_takes_the_key_from_its_old_action) {
    Bindings b = Bindings::defaults();
    CHECK(b.bind(Action::Walk, kShift) == Action::Duck);
    CHECK(b.find(kShift) == Action::Walk);
    CHECK(b.keys(Action::Duck).size() == 1);
    CHECK(!b.bind(Action::Walk, kShift));  // already there
    CHECK(b.keys(Action::Walk).size() == 1);
}

TEST(binding_a_full_action_drops_its_oldest_key) {
    Bindings b = Bindings::defaults();
    CHECK(b.keys(Action::Jump).size() == Bindings::kMaxKeys);
    b.bind(Action::Jump, 0x09);
    CHECK(b.keys(Action::Jump).size() == Bindings::kMaxKeys);
    CHECK(!b.find(kSpace));
    CHECK(b.find(0x09) == Action::Jump);
}

TEST(escape_cannot_be_bound) {
    Bindings b = Bindings::defaults();
    b.bind(Action::Jump, kEscapeKey);
    CHECK(b == Bindings::defaults());
}
