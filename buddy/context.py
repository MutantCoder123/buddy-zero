"""What the LLM sees: a small code-built summary always; full history only when asked (C10).

Why code builds the summary, not the LLM:
- It's free (no tokens), deterministic, and testable by equality.
- It can't silently drop the goal or a constraint. An LLM summary can, and a summary of a
  summary drifts further each time (compounding loss).
- Chat text can't inject instructions into it, because it's built from validated DB fields.
History is fetched from SQLite only for why/when questions, and only for that one call.
"""
import re

WHY_PATTERN = re.compile(r"\b(why|when|what changed|how come|history|earlier plan|previous plan)\b", re.I)


def is_why_question(text):
    return bool(WHY_PATTERN.search(text))


def build_summary(kb, profile, beliefs, plan):
    goal = kb.goals[profile["goal"]]
    lines = [f"Goal: {goal['label']}. Semester {profile.get('current_semester', 5)}, CPI {profile['cpi']}."]
    if profile.get("rejected"):
        lines.append("Rejected courses: " + ", ".join(profile["rejected"]))
    skills = []
    for s in sorted(goal["required"]):
        b = beliefs[s]
        tag = "mastered" if b["mastered"] else ("weak" if b["weak"] else "in progress")
        skills.append(f"{s} {b['score']:g}% ({tag})")
    lines.append("Skills: " + "; ".join(skills))
    for sem, items in sorted(plan["semesters"].items()):
        codes = [f"{i['code']}" if i["code"] else f"{i['slot']}: free" for i in items]
        lines.append(f"Sem {sem}: " + ", ".join(codes))
    if plan["practice"]:
        lines.append("Practice: " + ", ".join(p["skill"] for p in plan["practice"]))
    for w in plan["warnings"]:
        lines.append("Note: " + w)
    return "\n".join(lines)


CHECKED_FIELDS = ("skill", "score", "course", "grade", "goal")  # validated against the KB; `note` is free text, so left out


def fetch_history(store, limit=6):
    """Last `limit` plan versions with the event that caused each and its code-made changes."""
    lines = []
    for v in store.versions()[-limit:]:
        changes = "; ".join(f"{c['change']} {c['item']} ({c['because']})" for c in v["diff"]) or "first plan"
        payload = v["event_payload"] if isinstance(v["event_payload"], dict) else {}
        fields = {k: payload[k] for k in CHECKED_FIELDS if payload.get(k) is not None}
        lines.append(f"v{v['version']} after {v['event_kind']} {fields}: {changes}")
    return "\n".join(lines)
