#pragma once
// Key bindings and the conversion from timed input events to simulation commands.
#include <array>
#include <cstdint>
#include <deque>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <vector>

#include "bhop/movement.h"

namespace strafe {

// Keyboard keys use their macOS virtual key code. Mouse buttons and wheel directions follow.
using KeyCode = uint16_t;
inline constexpr KeyCode kMouseButtonBase = 0x100;  // + button number, 0 = left
inline constexpr KeyCode kWheelUp = 0x200;
inline constexpr KeyCode kWheelDown = 0x201;
inline constexpr KeyCode kEscapeKey = 0x35;

enum class Action : uint8_t {
    Forward, Back, Left, Right, Jump, Duck, Walk,
    Restart, RestartStage, SavePosition, LoadPosition,
    Count
};
inline constexpr size_t kActionCount = size_t(Action::Count);

struct ActionInfo {
    Action action;
    const char* id;     // in the settings file
    const char* label;  // shown to the player
};
std::span<const ActionInfo> actions();

std::string keyName(KeyCode key);    // shown to the player
void setKeyName(KeyCode key, std::string name);  // what the player's keyboard calls it. Before the game starts only
std::optional<KeyCode> keyNamed(std::string_view name);  // the opposite, whatever the case. "-" stands for a space
bool isBindable(KeyCode key);        // Escape always opens the menu, so it cannot be bound

class Bindings {
public:
    static constexpr size_t kMaxKeys = 3;

    static Bindings defaults();

    std::span<const KeyCode> keys(Action action) const { return keys_[size_t(action)]; }
    std::optional<Action> find(KeyCode key) const;

    // One key does one thing. Binding a key that another action uses takes it from that action,
    // which is returned so that the player can be told. The oldest key goes when the action is full.
    std::optional<Action> bind(Action action, KeyCode key);
    void unbind(Action action, KeyCode key);
    void clear(Action action) { keys_[size_t(action)].clear(); }

    bool operator==(const Bindings&) const = default;

private:
    std::array<std::vector<KeyCode>, kActionCount> keys_;
};

struct InputEvent {
    enum class Kind : uint8_t { KeyDown, KeyUp, MouseMove };
    double time = 0;  // seconds, same clock as the frame loop
    Kind kind = Kind::KeyDown;
    KeyCode key = 0;
    float dx = 0, dy = 0;  // mouse counts, right and down positive
};

// Collects events and hands out one Command per tick.
class PlayerInput {
public:
    void setBindings(Bindings bindings);
    void setLook(float sensitivity, bool invertPitch);

    void push(const InputEvent& event);  // events from different devices may arrive slightly out of order

    // Consumes the events up to `tickTime`. A key that went down and up again since the last
    // command still counts as down for this one, exactly like Source's button impulses.
    bhop::Command command(double tickTime);

    // Presses of actions that are not part of a Command, in order, from consumed events.
    std::vector<Action> takePresses();
    std::vector<InputEvent> takeKeys();  // every key press, bound or not, for the replay viewer

    // The newest angles, including events that no tick has consumed yet.
    float yaw() const;
    float pitch() const;
    void setAngles(float yaw, float pitch);
    float tickYaw() const { return yaw_; }  // as of the last command
    float tickPitch() const { return pitch_; }

    bool held(Action action) const { return buttons_[size_t(action)].held != 0; }
    void releaseAll();  // on losing focus or pausing

private:
    struct Button {
        uint8_t held = 0;  // one bit per bound key that is down
        bool pressed = false;
    };
    void apply(const InputEvent& event);
    void turn(float& yaw, float& pitch, const InputEvent& event) const;

    Bindings bindings_ = Bindings::defaults();
    std::array<Button, kActionCount> buttons_{};
    std::deque<InputEvent> pending_;
    std::vector<Action> presses_;
    std::vector<InputEvent> keys_;
    float degreesPerCount_ = 0;
    float pitchSign_ = 1;
    float yaw_ = 0, pitch_ = 0;
};

}  // namespace strafe
