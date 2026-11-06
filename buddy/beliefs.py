"""Turn evidence into a belief (0-100) per skill, and spot grade-vs-test conflicts.

Why this exists (decisions C3, C4, C5, A4, A5):
- Belief = weighted average of evidence scores, plus a prior of 50% with weight 1.
  The prior means "we don't know yet": one weak piece of evidence can't make you an expert.
- The weight depends on the evidence source AND on the kind of skill. For implementation
  skills, a course grade is weak evidence (labs were done with an AI agent; lab exams are often
  crammed; vivas are answered at the surface), so it gets 0.2. A hands-on check gets 3.0.
- Mastered = belief >= 75, and implementation skills also need at least one tested result
  ("demonstrated, not just completed").
- Conflict = a grade and a test for the same skill differ by more than 30 points.
  We never silently pick one; we flag it and schedule a re-check.

All thresholds are ASSUMPTIONS chosen for this build (not fitted to data). They are named
constants so they can be changed live and tuned later with real student data.
"""

PRIOR_SCORE = 50.0
PRIOR_WEIGHT = 1.0

WEIGHTS = {
    "concept": {"graded": 1.0, "tested": 1.0, "self_declared": 0.5},
    "impl":    {"graded": 0.2, "tested": 3.0, "self_declared": 0.5},
}

WEAK = 50.0          # below this: add practice
MASTERED = 75.0      # at or above this: no more courses needed for the skill
CONFLICT_GAP = 30.0  # grade vs test difference that we flag out loud


def grade_to_score(grade, grade_points):
    """IIT Patna grade -> 0-100 score (grade point x 10, e.g. BB = 8 -> 80)."""
    return grade_points[grade] * 10.0


def skill_belief(kind, items):
    """items: evidence dicts for ONE skill, each {"source", "score", ...}."""
    total = PRIOR_SCORE * PRIOR_WEIGHT
    weight = PRIOR_WEIGHT
    for e in items:
        w = WEIGHTS[kind][e["source"]]
        total += w * e["score"]
        weight += w
    score = round(total / weight, 1)

    graded = [e["score"] for e in items if e["source"] == "graded"]
    tested = [e["score"] for e in items if e["source"] == "tested"]
    conflict = None
    if graded and tested:
        latest_test = tested[-1]
        best_grade = max(graded)
        if abs(best_grade - latest_test) > CONFLICT_GAP:
            conflict = {"grade": best_grade, "test": latest_test}

    has_test = bool(tested)
    mastered = score >= MASTERED and (kind == "concept" or has_test)
    return {
        "score": score,
        "evidence_count": len(items),
        "has_test": has_test,
        "mastered": mastered,
        "weak": score < WEAK,
        "conflict": conflict,
    }


def all_beliefs(kb, evidence):
    """Belief for every skill in the KB. evidence: list of {"skill", "source", "score", "ref"}."""
    by_skill = {s: [] for s in kb.skills}
    for e in evidence:
        by_skill[e["skill"]].append(e)
    return {s: skill_belief(kb.skills[s]["kind"], by_skill[s]) for s in sorted(kb.skills)}


def gap(belief):
    """How far the skill is from mastery (0 if already there)."""
    return round(max(0.0, MASTERED - belief["score"]), 1)
