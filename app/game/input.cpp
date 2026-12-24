#include "game/input.h"

#include <algorithm>
#include <cctype>
#include <iterator>
#include <map>
#include <utility>

#include "game/units.h"

namespace strafe {
namespace {

constexpr ActionInfo kActions[] = {
    {Action::Forward, "forward", "Forward"},
    {Action::Back, "back", "Back"},
    {Action::Left, "left", "Strafe left"},
    {Action::Right, "right", "Strafe right"},
    {Action::Jump, "jump", "Jump"},
    {Action::Duck, "duck", "Duck"},
    {Action::Walk, "walk", "Walk"},
    {Action::Restart, "restart", "Restart run"},
    {Action::RestartStage, "restart_stage", "Back to stage"},
    {Action::SavePosition, "save_position", "Save position"},
    {Action::LoadPosition, "load_position", "Load position"},
};
static_assert(std::size(kActions) == kActionCount);

constexpr float kMaxPitch = 89;

// ANSI positions, until the shell says what is printed on the player's keyboard.
std::map<KeyCode, std::string>& keyNames() {
    static std::map<KeyCode, std::string> names = {
        {0x00, "A"}, {0x01, "S"}, {0x02, "D"}, {0x03, "F"}, {0x04, "H"}, {0x05, "G"}, {0x06, "Z"},
        {0x07, "X"}, {0x08, "C"}, {0x09, "V"}, {0x0A, "§"}, {0x0B, "B"}, {0x0C, "Q"}, {0x0D, "W"},
        {0x0E, "E"}, {0x0F, "R"}, {0x10, "Y"}, {0x11, "T"}, {0x12, "1"}, {0x13, "2"}, {0x14, "3"},
        {0x15, "4"}, {0x16, "6"}, {0x17, "5"}, {0x18, "="}, {0x19, "9"}, {0x1A, "7"}, {0x1B, "-"},
        {0x1C, "8"}, {0x1D, "0"}, {0x1E, "]"}, {0x1F, "O"}, {0x20, "U"}, {0x21, "["}, {0x22, "I"},
        {0x23, "P"}, {0x24, "Return"}, {0x25, "L"}, {0x26, "J"}, {0x27, "'"}, {0x28, "K"},
        {0x29, ";"}, {0x2A, "\\"}, {0x2B, ","}, {0x2C, "/"}, {0x2D, "N"}, {0x2E, "M"}, {0x2F, "."},
        {0x30, "Tab"}, {0x31, "Space"}, {0x32, "`"}, {0x33, "Delete"}, {0x35, "Esc"},
        {0x36, "Right Cmd"}, {0x37, "Cmd"}, {0x38, "Shift"}, {0x39, "Caps Lock"}, {0x3A, "Option"},
        {0x3B, "Ctrl"}, {0x3C, "Right Shift"}, {0x3D, "Right Option"}, {0x3E, "Right Ctrl"},
        {0x3F, "Fn"}, {0x41, "Num ."}, {0x43, "Num *"}, {0x45, "Num +"}, {0x47, "Num Clear"},
        {0x4B, "Num /"}, {0x4C, "Num Enter"}, {0x4E, "Num -"}, {0x51, "Num ="}, {0x52, "Num 0"},
        {0x53, "Num 1"}, {0x54, "Num 2"}, {0x55, "Num 3"}, {0x56, "Num 4"}, {0x57, "Num 5"},
        {0x58, "Num 6"}, {0x59, "Num 7"}, {0x5B, "Num 8"}, {0x5C, "Num 9"}, {0x60, "F5"},
        {0x61, "F6"}, {0x62, "F7"}, {0x63, "F3"}, {0x64, "F8"}, {0x65, "F9"}, {0x67, "F11"},
        {0x69, "F13"}, {0x6B, "F14"}, {0x6D, "F10"}, {0x6F, "F12"}, {0x71, "F15"}, {0x72, "Help"},
        {0x73, "Home"}, {0x74, "Page Up"}, {0x75, "Forward Delete"}, {0x76, "F4"}, {0x77, "End"},
        {0x78, "F2"}, {0x79, "Page Down"}, {0x7A, "F1"}, {0x7B, "Left Arrow"},
        {0x7C, "Right Arrow"}, {0x7D, "Down Arrow"}, {0x7E, "Up Arrow"},
        {kMouseButtonBase, "Left Click"}, {kMouseButtonBase + 1, "Right Click"},
        {kMouseButtonBase + 2, "Middle Click"}, {kWheelUp, "Wheel Up"}, {kWheelDown, "Wheel Down"},
    };
    return names;
}

}  // namespace

std::span<const ActionInfo> actions() { return kActions; }

std::string keyName(KeyCode key) {
    if (const auto it = keyNames().find(key); it != keyNames().end()) return it->second;
    if (key > kMouseButtonBase && key < kWheelUp) return "Mouse " + std::to_string(key - kMouseButtonBase + 1);
    return "Key " + std::to_string(key);
}

void setKeyName(KeyCode key, std::string name) { keyNames()[key] = std::move(name); }

std::optional<KeyCode> keyNamed(std::string_view name) {
    const auto same = [](char a, char b) { return tolower(a) == tolower(b) || (a == '-' && b == ' '); };
    for (const auto& [key, text] : keyNames())
        if (std::ranges::equal(name, std::string_view(text), same)) return key;
    return std::nullopt;
}

bool isBindable(KeyCode key) { return key != kEscapeKey && key <= kWheelDown; }

Bindings Bindings::defaults() {
    Bindings b;
    const auto set = [&](Action action, std::vector<KeyCode> keys) { b.keys_[size_t(action)] = std::move(keys); };
    set(Action::Forward, {0x0D});
    set(Action::Back, {0x01});
    set(Action::Left, {0x00});
    set(Action::Right, {0x02});
    set(Action::Jump, {0x31, kWheelDown, kWheelUp});
    set(Action::Duck, {0x3B, 0x38});
    set(Action::Restart, {0x0F});
    set(Action::RestartStage, {0x11});
    set(Action::SavePosition, {0x03});
    set(Action::LoadPosition, {0x05});
    return b;
}

std::optional<Action> Bindings::find(KeyCode key) const {
    for (size_t i = 0; i < kActionCount; ++i)
        if (std::ranges::find(keys_[i], key) != keys_[i].end()) return Action(i);
    return std::nullopt;
}

std::optional<Action> Bindings::bind(Action action, KeyCode key) {
    if (!isBindable(key)) return std::nullopt;
    const std::optional<Action> previous = find(key);
    if (previous == action) return std::nullopt;
    if (previous) unbind(*previous, key);
    auto& keys = keys_[size_t(action)];
    if (keys.size() == kMaxKeys) keys.erase(keys.begin());
    keys.push_back(key);
    return previous;
}

void Bindings::unbind(Action action, KeyCode key) { std::erase(keys_[size_t(action)], key); }

void PlayerInput::setBindings(Bindings bindings) {
    bindings_ = std::move(bindings);
    releaseAll();
}

void PlayerInput::setLook(float sensitivity, bool invertPitch) {
    degreesPerCount_ = degreesPerCount(sensitivity);
    pitchSign_ = invertPitch ? -1.0f : 1.0f;
}

void PlayerInput::push(const InputEvent& event) {
    auto at = pending_.end();
    while (at != pending_.begin() && std::prev(at)->time > event.time) --at;
    pending_.insert(at, event);
}

void PlayerInput::turn(float& yaw, float& pitch, const InputEvent& event) const {
    yaw = wrapDegrees(yaw - event.dx * degreesPerCount_);
    pitch = std::clamp(pitch + event.dy * degreesPerCount_ * pitchSign_, -kMaxPitch, kMaxPitch);
}

void PlayerInput::apply(const InputEvent& event) {
    if (event.kind == InputEvent::Kind::MouseMove) return turn(yaw_, pitch_, event);
    if (event.kind == InputEvent::Kind::KeyDown) keys_.push_back(event);
    const std::optional<Action> action = bindings_.find(event.key);
    if (!action) return;
    Button& button = buttons_[size_t(*action)];
    const auto keys = bindings_.keys(*action);
    const uint8_t bit = uint8_t(1u << (std::ranges::find(keys, event.key) - keys.begin()));
    if (event.kind == InputEvent::Kind::KeyUp) {
        button.held &= uint8_t(~bit);
        return;
    }
    if (button.held & bit) return;
    button.held |= bit;
    button.pressed = true;
    if (*action >= Action::Restart) presses_.push_back(*action);
}

bhop::Command PlayerInput::command(double tickTime) {
    while (!pending_.empty() && pending_.front().time <= tickTime) {
        apply(pending_.front());
        pending_.pop_front();
    }
    const auto down = [&](Action action) {
        const Button& b = buttons_[size_t(action)];
        return b.held != 0 || b.pressed;
    };
    bhop::Command cmd;
    cmd.yaw = yaw_;
    cmd.pitch = pitch_;
    cmd.forward = int8_t(down(Action::Forward) - down(Action::Back));
    cmd.side = int8_t(down(Action::Right) - down(Action::Left));
    cmd.buttons = uint8_t((down(Action::Jump) ? bhop::kJump : 0) | (down(Action::Duck) ? bhop::kDuck : 0) |
                          (down(Action::Walk) ? bhop::kWalk : 0));
    for (Button& b : buttons_) b.pressed = false;
    return cmd;
}

std::vector<Action> PlayerInput::takePresses() {
    keys_.clear();
    return std::exchange(presses_, {});
}

std::vector<InputEvent> PlayerInput::takeKeys() {
    presses_.clear();
    return std::exchange(keys_, {});
}

float PlayerInput::yaw() const {
    float yaw = yaw_, pitch = pitch_;
    for (const InputEvent& e : pending_)
        if (e.kind == InputEvent::Kind::MouseMove) turn(yaw, pitch, e);
    return yaw;
}

float PlayerInput::pitch() const {
    float yaw = yaw_, pitch = pitch_;
    for (const InputEvent& e : pending_)
        if (e.kind == InputEvent::Kind::MouseMove) turn(yaw, pitch, e);
    return pitch;
}

void PlayerInput::setAngles(float yaw, float pitch) {
    yaw_ = wrapDegrees(yaw);
    pitch_ = pitch;
}

void PlayerInput::releaseAll() {
    for (Button& b : buttons_) b = {};
    pending_.clear();
    presses_.clear();
    keys_.clear();
}

}  // namespace strafe
