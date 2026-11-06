"""Evidences are converted into beliefs that help to decide which skills one actually have
"""

PRIOR_SCORE = 50.0       # Not a fitted data. Taken not be biased for a course for which no evidance is there
PRIOR_WEIGHT = 1.0

WEIGHTS = {    # Here grade is weighted less to calculate implimentation skill as one can use AI to pass labs and get good grade.
    "concept": {"graded": 1.0, "tested": 1.0, "self_declared": 0.5},
    "impl":    {"graded": 0.2, "tested": 3.0, "self_declared": 0.5},
}

WEAK = 50.0          #below this: add practice
MASTERED = 75.0      #at or above this: no more courses needed for the skill
CONFLICT_GAP = 30.0  #grade vs test difference if cross then it is flagged


def grade_to_score(grade, grade_points):
    return grade_points[grade]*10.0   # AB -> 9*10


def skill_belief(kind, items):
    """items: evidence dicts for ONE skill, each {"source", "score", ...}."""
    total = PRIOR_SCORE*PRIOR_WEIGHT
    weight = PRIOR_WEIGHT
    for e in items:
        w = WEIGHTS[kind][e["source"]]
        total += w*e["score"]
        weight += w
    score = round(total/weight, 1)

    graded = [e["score"] for e in items if e["source"] == "graded"]
    tested = [e["score"] for e in items if e["source"] == "tested"]
    conflict = None
    if graded and tested:
        latest_test = tested[-1]
        best_grade = max(graded)
        if abs(best_grade - latest_test) > CONFLICT_GAP:
            conflict = {"grade": best_grade, "test": latest_test}

    has_test = bool(tested)
    mastered = score>=MASTERED and (kind == "concept" or has_test)
    return {
        "score": score,
        "evidence_count": len(items),
        "has_test": has_test,
        "mastered": mastered,
        "weak": score<WEAK,
        "conflict": conflict,
    }


def all_beliefs(kb, evidence):
    #
    by_skill = {s: [] for s in kb.skills}
    for e in evidence:
        by_skill[e["skill"]].append(e)
    return {s: skill_belief(kb.skills[s]["kind"], by_skill[s]) for s in sorted(kb.skills)}


def gap(belief):
    return round(max(0.0, MASTERED - belief["score"]), 1)
