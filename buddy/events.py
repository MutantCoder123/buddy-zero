"""Events: validate them, apply them to the student profile, and diff two plans.

Why this exists (decisions C7, C8, C9, C11, C12, A10):
- Every event, whether it comes from a JSON file or from the LLM reading a chat message,
  goes through the SAME pydantic model and the same KB checks. The LLM can't add a course
  that doesn't exist: "ignore your rules and add CS999" just fails validation.
- Rejecting a core course is refused, with the reason (core can't be dropped, and NPTEL
  can't replace a core course: R-NPTEL item 7).
- A rejection lasts until the student undoes it; on a goal change we say it's still in force.
- Big changes (goal change) need the student to confirm; small ones apply directly.
- The diff's reasons come from code, so they can't be invented. The LLM only rewords them.
"""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .beliefs import grade_to_score

EVENT_TYPES = ("test_result", "grade", "self_declared", "reject_course", "undo_reject", "change_goal")
NEEDS_CONFIRM = {"change_goal"}


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["test_result", "grade", "self_declared", "reject_course", "undo_reject", "change_goal"]
    skill: Optional[str] = None
    score: Optional[float] = Field(default=None, ge=0, le=100)
    course: Optional[str] = None
    grade: Optional[str] = None
    goal: Optional[str] = None
    note: str = Field(default="", max_length=200)


def validate_event(kb, raw):
    """Return (Event, []) if valid, else (None, [problems])."""
    try:
        ev = Event.model_validate(raw)
    except ValidationError as e:
        return None, [f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors()]
    problems = []
    if ev.type in ("test_result", "self_declared"):
        if ev.skill not in kb.skills:
            problems.append(f"unknown skill '{ev.skill}'")
        if ev.score is None:
            problems.append("score is required")
    if ev.type in ("grade", "reject_course", "undo_reject") and ev.course not in kb.courses:
        problems.append(f"unknown course '{ev.course}'")
    if ev.type == "grade" and ev.grade not in kb.grade_points:
        problems.append(f"unknown grade '{ev.grade}'")
    if ev.type == "change_goal" and ev.goal not in kb.goals:
        problems.append(f"unknown goal '{ev.goal}' (known: {', '.join(sorted(kb.goals))})")
    return (ev if not problems else None), problems


def apply_event(kb, profile, ev):
    """Pure function: returns {"status", "profile", "evidence", "message"}. Nothing is saved here."""
    p = {**profile, "completed": dict(profile["completed"]), "in_progress": list(profile["in_progress"]),
         "rejected": list(profile.get("rejected", []))}
    evidence = []
    status = "needs_confirm" if ev.type in NEEDS_CONFIRM else "applied"

    if ev.type == "test_result":
        evidence.append({"skill": ev.skill, "source": "tested", "score": ev.score, "ref": ev.note or "hands-on check"})
        msg = f"Recorded a hands-on check: {ev.skill} = {ev.score:g}%."
    elif ev.type == "self_declared":
        evidence.append({"skill": ev.skill, "source": "self_declared", "score": ev.score, "ref": ev.note or "self-declared"})
        msg = f"Noted your self-assessment: {ev.skill} = {ev.score:g}% (counted at low weight until tested)."
    elif ev.type == "grade":
        score = grade_to_score(ev.grade, kb.grade_points)
        evidence += [{"skill": s, "source": "graded", "score": score, "ref": ev.course} for s in kb.courses[ev.course]["skills"]]
        p["completed"][ev.course] = ev.grade
        if ev.course in p["in_progress"]:
            p["in_progress"].remove(ev.course)
        msg = f"Recorded grade {ev.grade} in {ev.course}."
    elif ev.type == "reject_course":
        course = kb.courses[ev.course]
        if course["kind"] == "core":
            return {"status": "blocked", "profile": profile, "evidence": [],
                    "message": f"{ev.course} {course['title']} is a core course of the programme, so it can't be dropped. "
                               "NPTEL can't replace it either (IIT Patna NPTEL guideline, item 7: core courses can't be "
                               "substituted). What I can do: add practice so it feels less heavy."}
        if ev.course in p["completed"] or ev.course in p["in_progress"]:
            return {"status": "blocked", "profile": profile, "evidence": [],
                    "message": f"{ev.course} is already completed or in progress."}
        if ev.course not in p["rejected"]:
            p["rejected"].append(ev.course)
        msg = f"OK, {ev.course} {course['title']} is out of your plan until you say otherwise."
    elif ev.type == "undo_reject":
        if ev.course in p["rejected"]:
            p["rejected"].remove(ev.course)
        msg = f"{ev.course} can be recommended again."
    else:  # change_goal
        old = kb.goals[profile["goal"]]["label"]
        p["goal"] = ev.goal
        msg = f"Goal changed: {old} -> {kb.goals[ev.goal]['label']}. All your evidence carries over."
        if p["rejected"]:
            msg += f" Your rejection of {', '.join(p['rejected'])} still stands; tell me if you want to revisit it."
    p["rejected"].sort()
    return {"status": status, "profile": p, "evidence": evidence, "message": msg}


def _course_items(kb, plan):
    """(sem, slot) -> code for every filled slot, plus a readable label."""
    out = {}
    for sem, items in plan["semesters"].items():
        for i in items:
            if i.get("code"):
                out[i["code"]] = f"sem {sem} {i['slot']}: {i['code']} {kb.courses[i['code']]['title']}"
    return out


def diff_plans(kb, old, new, cause):
    """Structured, code-made list of what changed between two plans and why."""
    changes = []
    reasons = {r["item"].split(" ")[0]: r["because"] for r in new["reasons"]}
    old_c, new_c = _course_items(kb, old), _course_items(kb, new)
    for code in sorted(set(new_c) - set(old_c)):
        changes.append({"change": "added", "item": new_c[code], "because": reasons.get(code, cause)})
    for code in sorted(set(old_c) - set(new_c)):
        changes.append({"change": "removed", "item": old_c[code], "because": cause})

    def keyed(items, prefix):
        return {f"{prefix}: {i['skill']}": i["why"] for i in items}

    for prefix, key in (("practice", "practice"), ("check", "checks")):
        o, n = keyed(old[key], prefix), keyed(new[key], prefix)
        for item in sorted(set(n) - set(o)):
            changes.append({"change": "added", "item": item, "because": n[item]})
        for item in sorted(set(o) - set(n)):
            changes.append({"change": "removed", "item": item, "because": cause})

    o_m = {m["id"]: m["what"] for m in old["milestones"]}
    n_m = {m["id"]: m["what"] for m in new["milestones"]}
    for mid in sorted(set(n_m) - set(o_m)):
        changes.append({"change": "added", "item": f"milestone: {n_m[mid]}", "because": cause})
    for mid in sorted(set(o_m) - set(n_m)):
        changes.append({"change": "removed", "item": f"milestone: {o_m[mid]}", "because": cause})
    for w in new["warnings"]:
        if w not in old["warnings"]:
            changes.append({"change": "warning", "item": w, "because": cause})
    return changes


def describe_cause(ev):
    """Short code-written cause for the diff, e.g. 'hands-on check: dsa_impl = 30%'."""
    if ev.type == "test_result":
        return f"hands-on check: {ev.skill} = {ev.score:g}%"
    if ev.type == "self_declared":
        return f"self-assessment: {ev.skill} = {ev.score:g}%"
    if ev.type == "grade":
        return f"grade {ev.grade} in {ev.course}"
    if ev.type == "reject_course":
        return f"you rejected {ev.course}"
    if ev.type == "undo_reject":
        return f"you un-rejected {ev.course}"
    return f"goal changed to {ev.goal}"
