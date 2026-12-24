#pragma once
// Random plans for the search to try.
#include "driver.h"

namespace bhop::bot {

Plan drawPlan(const Course& course, const PlayerState& player, float along, const Skill& skill,
              Random& random);
// A plan like `plan`. `amount` is about 1 for clearly different and 0.1 for nearly the same.
Plan varyPlan(Plan plan, float amount, const Skill& skill, Random& random);

}  // namespace bhop::bot
