"""Load the knowledge base (courses, programme layout, rules, goals) and check it is consistent.

Why this exists: every other module trusts the KB. If a course points to a skill that doesn't
exist, or a slot lists an unknown course, we want to fail loudly at load time, not produce a
silently wrong plan later. Plain dicts + one validate() function (decision B2), no framework.
"""
import json
from dataclasses import dataclass
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


class KBError(Exception):
    pass


@dataclass
class KB:
    courses: dict      # code -> course record
    programme: dict    # semesters VI-VIII: core courses and elective slots
    rules: dict        # rule id -> rule record
    grade_points: dict # "AA" -> 10 ...
    skills: dict       # skill id -> {"kind": "concept"|"impl", "label": ...}
    goals: dict        # goal id -> {"label", "required": {skill: why}, "milestones": [...]}
    practice: dict     # skill id -> {"title", "url"}

    def is_lecture(self, code):
        """Lecture-based = has lecture hours (L > 0). NPTEL courses count as lecture courses."""
        course = self.courses[code]
        if course["kind"] == "nptel":
            return True
        return int(course["ltpc"].split("-")[0]) > 0


def _read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_kb(data_dir=DATA_DIR):
    data_dir = Path(data_dir)
    courses = {c["code"]: c for c in _read(data_dir / "courses.json")["courses"]}
    programme = _read(data_dir / "programme.json")
    rules_file = _read(data_dir / "rules.json")
    goals_file = _read(data_dir / "goals.json")
    practice = {k: v for k, v in goals_file["practice"].items() if not k.startswith("_")}
    kb = KB(
        courses=courses,
        programme=programme,
        rules={r["id"]: r for r in rules_file["rules"]},
        grade_points=rules_file["grade_points"],
        skills=goals_file["skills"],
        goals=goals_file["goals"],
        practice=practice,
    )
    problems = validate(kb)
    if problems:
        raise KBError("Knowledge base is inconsistent:\n- " + "\n- ".join(problems))
    return kb


def validate(kb):
    """Return a list of human-readable problems (empty list = KB is fine)."""
    problems = []
    for code, c in kb.courses.items():
        for s in c["skills"] + c["needs_skills"]:
            if s not in kb.skills:
                problems.append(f"{code}: unknown skill '{s}'")
        for p in c["prereqs"]:
            if p not in kb.courses:
                problems.append(f"{code}: unknown prerequisite '{p}'")
        if not c.get("source", {}).get("doc"):
            problems.append(f"{code}: no source")
    for sem, layout in kb.programme["semesters"].items():
        for code in layout["core"]:
            if code not in kb.courses:
                problems.append(f"semester {sem}: unknown core course '{code}'")
        for slot in layout["slots"]:
            for code in slot["options"]:
                if code not in kb.courses:
                    problems.append(f"semester {sem} {slot['slot']}: unknown option '{code}'")
    for gid, g in kb.goals.items():
        for s in g["required"]:
            if s not in kb.skills:
                problems.append(f"goal {gid}: unknown skill '{s}'")
    for s in kb.practice:
        if s not in kb.skills:
            problems.append(f"practice: unknown skill '{s}'")
    for s, info in kb.skills.items():
        if info["kind"] not in ("concept", "impl"):
            problems.append(f"skill {s}: kind must be concept or impl")
    return problems
