#pragma once
#include "course.h"

namespace bhop::bot {

// Makes a finished run look where it is going. Pitch does not affect movement.
void setPitch(const Course& course, std::vector<Command>& commands);

}  // namespace bhop::bot
