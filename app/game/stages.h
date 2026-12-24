#pragma once
// What the parts of a map are called, on the HUD and in the menus.
#include <cstdint>
#include <string>
#include <vector>

namespace strafe {

struct StageNames {
    // A map in one piece only has checkpoints. They measure the time and say nothing about where a fall leads.
    bool onePiece = false;
    std::vector<std::string> names;  // by stage. Empty or missing ones only have their number

    std::string reached(uint32_t stage) const {
        if (stage < names.size() && !names[stage].empty()) return names[stage];
        return onePiece ? "Checkpoint " + std::to_string(stage) : "Stage " + std::to_string(stage + 1);
    }

    // Under the timer, "Stage 2 of 9". Empty if there is nothing to say yet.
    std::string progress(uint32_t stage, uint32_t count) const {
        if (count <= 1 || (onePiece && stage == 0)) return "";
        const std::string name = stage < names.size() && !names[stage].empty() ? names[stage] + ", " : "";
        const uint32_t number = onePiece ? stage : stage + 1, all = onePiece ? count - 1 : count;
        return name + (onePiece ? (name.empty() ? "Checkpoint " : "checkpoint ") : (name.empty() ? "Stage " : "stage ")) + std::to_string(number) +
               " of " + std::to_string(all);
    }

    // For the map list.
    std::string summary(uint32_t count) const {
        if (count <= 1) return "One stage";
        if (!onePiece) return std::to_string(count) + " stages";
        return "In one piece, with " + (count == 2 ? std::string("one checkpoint") : std::to_string(count - 1) + " checkpoints");
    }
};

}  // namespace strafe
