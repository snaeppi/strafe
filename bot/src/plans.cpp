#include "plans.h"

namespace bhop::bot {

Plan drawPlan(const Course& course, const PlayerState& p, float along, const Skill& skill,
              Random& random) {
    Plan plan;
    if (p.onGround()) {
        const bool slow = length2D(p.velocity) < 200;
        if (random.chance(slow ? 0.8f : 0.2f)) plan.runTime = random.in(0.02f, slow ? 0.8f : 0.4f);
        if (random.chance(0.12f)) {
            plan.jump = false;
            plan.runTime = random.in(0.1f, 0.5f);
        }
    }
    plan.lookahead = random.in(0.2f, 1.1f);
    plan.sideways = random.normal() * 0.35f * std::min(course.route().radius(along), 128.0f);
    plan.upwards = random.normal() * 45;
    plan.weave = random.chance(0.85f);
    plan.strafeRate = random.inLog(skill.slowestStrafe, skill.fastestStrafe);
    plan.strafeReach = random.in(skill.narrowestStrafe, skill.widestStrafe);
    if (random.chance(0.05f)) plan.duckAfter = random.in(0.05f, 0.6f);
    plan.rampTime = random.in(0.15f, 0.6f);
    return plan;
}

Plan varyPlan(Plan plan, float amount, const Skill& skill, Random& random) {
    if (plan.runTime > 0) plan.runTime = std::clamp(plan.runTime + random.normal() * 0.1f * amount, 0.0f, 1.0f);
    plan.lookahead = std::clamp(plan.lookahead + random.normal() * 0.2f * amount, 0.12f, 1.4f);
    plan.sideways += random.normal() * 25 * amount;
    plan.upwards += random.normal() * 30 * amount;
    plan.strafeRate = std::clamp(plan.strafeRate * std::exp(random.normal() * 0.35f * amount),
                              skill.slowestStrafe, skill.fastestStrafe);
    plan.strafeReach = std::clamp(plan.strafeReach * std::exp(random.normal() * 0.25f * amount),
                                  skill.narrowestStrafe, skill.widestStrafe);
    plan.rampTime = std::clamp(plan.rampTime + random.normal() * 0.1f * amount, 0.1f, 0.7f);
    return plan;
}

}  // namespace bhop::bot
