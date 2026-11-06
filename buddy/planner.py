"""Deterministic planner: beliefs + goal + rules -> a plan for semesters VI-VIII.

Why this exists (decisions A6, A7, C6, C8): the plan is built by code, never by the LLM, so the
same input always gives the same plan, and every item carries a reason that code wrote.

How it works:
1. Gap per required skill = max(0, 75 - belief). Core and in-progress courses already teach
   their skills, so those skills count as "covered".
2. Greedy fill of the elective slots: always take the (slot, course) pair that closes the most
   uncovered gap. Ties: keep what the previous plan had (so small events cause small diffs),
   then earlier semester, then course code.
3. CGPA guard (A7): at most one "stretch" elective per semester (one that needs a skill the
   student is currently weak in), so a semester isn't stacked with risky courses.
4. If a needed skill is still uncovered, use NPTEL, but only in an elective slot and within
   8 credits (rule R-NPTEL). NPTEL is the fallback, not the first choice.
5. Practice items for weak implementation skills; hands-on checks for implementation skills we
   only know from grades; a re-check wherever a grade and a test conflict.
Nothing here reads the clock, so the plan has no timestamps and its fingerprint is stable (B7).
"""
import hashlib
import json

from .beliefs import gap

MAX_STRETCH_PER_SEMESTER = 1


def fingerprint(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _describe(skill, belief):
    if belief["evidence_count"] == 0:
        return f"{skill} (no evidence yet)"
    return f"{skill} (belief {belief['score']:g}%)"


def _previous_choices(previous):
    """(semester, slot) -> code, from the previous plan version."""
    if not previous:
        return {}
    return {(sem, i["slot"]): i["code"]
            for sem, items in previous["semesters"].items() for i in items if i["slot"] != "core"}


def build_plan(kb, profile, beliefs, previous=None):
    goal = kb.goals[profile["goal"]]
    required = sorted(goal["required"])
    gaps = {s: gap(beliefs[s]) for s in required}
    rejected = set(profile.get("rejected", []))
    done = set(profile["completed"]) | set(profile["in_progress"])
    prev = _previous_choices(previous)
    sems = [str(s) for s in kb.programme["plan_semesters"]]
    reasons, warnings = [], []

    semesters = {s: [] for s in sems}
    covered = set()
    for code in sorted(profile["in_progress"]):
        covered |= set(kb.courses[code]["skills"])
    for s in sems:
        for code in kb.programme["semesters"][s]["core"]:
            semesters[s].append({"slot": "core", "code": code})
            covered |= set(kb.courses[code]["skills"])

    # Courses available before each semester (for prerequisite checks).
    def available_before(sem):
        avail = set(done)
        for s in sems:
            if int(s) < int(sem):
                avail |= {i["code"] for i in semesters[s] if i.get("code")}
        return avail

    open_slots = [(s, slot["slot"], slot["options"]) for s in sems for slot in kb.programme["semesters"][s]["slots"]]
    stretch_count = {s: 0 for s in sems}
    chosen = set()

    while open_slots:
        best = None
        for sem, slot, options in open_slots:
            avail = available_before(sem)
            for code in options:
                course = kb.courses[code]
                if code in rejected or code in done or code in chosen:
                    continue
                if any(p not in avail for p in course["prereqs"]):
                    continue
                stretch = any(beliefs[s]["weak"] for s in course["needs_skills"])
                if stretch and stretch_count[sem] >= MAX_STRETCH_PER_SEMESTER:
                    continue
                closes = [s for s in course["skills"] if s in gaps and gaps[s] > 0 and s not in covered]
                gain = round(sum(gaps[s] for s in closes), 1)
                key = (-gain, 0 if prev.get((sem, slot)) == code else 1, int(sem), code)
                if best is None or key < best[0]:
                    best = (key, sem, slot, code, closes, stretch, gain)
        if best is None or best[6] <= 0:
            break
        _, sem, slot, code, closes, stretch, gain = best
        semesters[sem].append({"slot": slot, "code": code})
        chosen.add(code)
        covered |= set(kb.courses[code]["skills"])
        stretch_count[sem] += int(stretch)
        open_slots = [o for o in open_slots if (o[0], o[1]) != (sem, slot)]
        reasons.append({"item": f"{code} ({slot}, sem {sem})",
                        "because": "closes the gap in " + ", ".join(_describe(s, beliefs[s]) for s in closes)})
        if stretch:
            warnings.append(f"{code} is a stretch course for you (needs {', '.join(kb.courses[code]['needs_skills'])}); "
                            "do the practice items first to protect your CGPA.")

    # NPTEL fallback for skills no available IITP course covers.
    nptel_used = sum(kb.courses[c]["credits"] for c in profile["completed"] if kb.courses.get(c, {}).get("kind") == "nptel")
    max_nptel = kb.rules["R-NPTEL"]["check"]["max_nptel_credits"]
    for code in sorted(c for c, x in kb.courses.items() if x["kind"] == "nptel"):
        course = kb.courses[code]
        closes = [s for s in course["skills"] if s in gaps and gaps[s] > 0 and s not in covered]
        if not closes or code in rejected or code in done or not open_slots:
            continue
        if nptel_used + course["credits"] > max_nptel:
            warnings.append(f"{code} would exceed the {max_nptel}-credit NPTEL limit (R-NPTEL).")
            continue
        sem, slot, _ = open_slots.pop(0)   # earliest free elective slot
        semesters[sem].append({"slot": slot, "code": code})
        nptel_used += course["credits"]
        covered |= set(course["skills"])
        reasons.append({"item": f"{code} ({slot}, sem {sem})",
                        "because": f"no available IIT Patna course covers {', '.join(closes)}; NPTEL may fill an elective slot "
                                   f"(R-NPTEL: electives only, max {max_nptel} credits; needs DAPC approval)"})

    for sem, slot, _ in open_slots:
        semesters[sem].append({"slot": slot, "code": None})

    # Say clearly what a rejection costs (C8).
    for code in sorted(rejected):
        lost = [s for s in kb.courses[code]["skills"] if s in gaps and gaps[s] > 0 and s not in covered]
        if lost:
            warnings.append(f"You rejected {code}; nothing in the plan now covers {', '.join(lost)}.")

    practice, checks = [], []
    for s in required:
        b, kind = beliefs[s], kb.skills[s]["kind"]
        if b["conflict"]:
            warnings.append(f"Conflict on {s}: grade says {b['conflict']['grade']:g}%, hands-on test says "
                            f"{b['conflict']['test']:g}%. Not ignoring either: practice, then re-check.")
        if b["weak"] and s in kb.practice:
            practice.append({"skill": s, **kb.practice[s], "why": f"{s} belief {b['score']:g}% is below 50%"})
            checks.append({"skill": s, "why": "re-check after the practice"})
        elif kind == "impl" and not b["has_test"] and b["evidence_count"] > 0:
            checks.append({"skill": s, "why": "only grades/self-report so far; show it with a hands-on check"})

    for sem in sems:
        semesters[sem].sort(key=lambda i: (i["slot"] != "core", i["slot"], i["code"] or ""))

    return {
        "goal": profile["goal"],
        "semesters": semesters,
        "practice": practice,
        "checks": checks,
        "milestones": goal["milestones"],
        "reasons": reasons,
        "warnings": warnings,
    }
