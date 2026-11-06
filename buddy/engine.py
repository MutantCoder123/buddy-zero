"""The buddy itself: glues KB, store, beliefs, planner, checker, events and the LLM together.

Why this exists: the CLI and the Streamlit UI both call these few methods, so the logic
lives in one place. Flow for every event:
  validate -> apply (pure) -> save event + evidence -> beliefs -> plan -> check -> diff -> explain -> save version
If the checker finds a violation, the version is NOT saved (a bad plan never reaches the student).
"""
import re

from . import prompts
from .beliefs import all_beliefs, grade_to_score
from .checker import check_plan
from .context import build_summary, fetch_history, is_why_question
from .events import apply_event, describe_cause, diff_plans, validate_event
from .planner import build_plan, fingerprint

COURSE_CODE = re.compile(r"\b(?:CS\d{4}|NOC-\d+)\b")


class PlanError(Exception):
    pass


class Buddy:
    def __init__(self, kb, store, llm):
        self.kb, self.store, self.llm = kb, store, llm

    # ---------- state ----------
    def start(self, student):
        """Reset history and create plan v1 from the student file."""
        self.store.reset()
        profile = {"goal": student["goal"], "completed": dict(student["completed"]),
                   "in_progress": list(student["in_progress"]), "rejected": [], "cpi": student["cpi"],
                   "current_semester": student["current_semester"]}
        seq = self.store.add_event("init", {"student": student["name"], "goal": student["goal"]})
        evidence = []
        for code, grade in sorted(student["completed"].items()):
            score = grade_to_score(grade, self.kb.grade_points)
            evidence += [{"skill": s, "source": "graded", "score": score, "ref": code} for s in self.kb.courses[code]["skills"]]
        for d in student.get("self_declared", []):
            evidence.append({"skill": d["skill"], "source": "self_declared", "score": d["score"], "ref": d.get("note", "self")})
        self.store.add_evidence(seq, evidence)
        plan = self._plan(profile, previous=None)
        self.store.save_version(seq, profile, plan, fingerprint(plan), [], "First plan.")
        return self.state()

    def state(self):
        v = self.store.latest_version()
        if v is None:
            return None
        beliefs = all_beliefs(self.kb, self.store.all_evidence())
        return {"version": v["version"], "profile": v["profile"], "plan": v["plan"], "beliefs": beliefs,
                "fingerprint": v["fingerprint"], "diff": v["diff"], "message": v["message"]}

    def _plan(self, profile, previous, extra_evidence=()):
        beliefs = all_beliefs(self.kb, self.store.all_evidence() + list(extra_evidence))
        plan = build_plan(self.kb, profile, beliefs, previous)
        violations = check_plan(self.kb, profile, plan)
        if violations:
            raise PlanError("; ".join(f"[{x['rule']}] {x['message']}" for x in violations))
        return plan

    # ---------- events ----------
    def handle_event(self, raw, confirmed=True):
        """Returns {"status", "message", "diff", "version", "explanation", "source"}."""
        ev, problems = validate_event(self.kb, raw)
        if problems:
            return {"status": "invalid", "message": "I couldn't use that: " + "; ".join(problems), "diff": []}
        current = self.state()
        result = apply_event(self.kb, current["profile"], ev)
        cause = describe_cause(ev)

        if result["status"] == "blocked":
            self.store.add_event("blocked_" + ev.type, ev.model_dump(exclude_none=True))
            return {"status": "blocked", "message": result["message"], "diff": []}

        new_plan = self._plan(result["profile"], current["plan"], result["evidence"])
        diff = diff_plans(self.kb, current["plan"], new_plan, cause)
        if result["status"] == "needs_confirm" and not confirmed:
            return {"status": "needs_confirm", "message": result["message"] + " Confirm to apply this change.",
                    "diff": diff, "preview": new_plan}

        seq = self.store.add_event(ev.type, ev.model_dump(exclude_none=True))
        self.store.add_evidence(seq, result["evidence"])
        explanation, source = self.explain(cause, diff)
        message = result["message"] + " " + explanation
        version = self.store.save_version(seq, result["profile"], new_plan, fingerprint(new_plan), diff, message)
        return {"status": "applied", "message": message, "diff": diff, "version": version, "source": source}

    def explain(self, cause, diff):
        """LLM rewords the code-made diff. Fallback: the plain code reasons."""
        if not diff:
            return "Your plan didn't need to change.", "code"
        lines = "\n".join(f"- {c['change']}: {c['item']} (because {c['because']})" for c in diff)

        def plain():
            parts = [c["item"] if c["change"] == "warning" else f"{c['change'].capitalize()} {c['item']} (because {c['because']})."
                     for c in diff]
            return " ".join(parts)

        allowed = set(COURSE_CODE.findall(lines))

        def no_new_courses(text):  # guard: the LLM may not mention a course the diff doesn't contain
            return set(COURSE_CODE.findall(text)) <= allowed

        msgs = [{"role": "user", "content": prompts.EXPLAIN_CHANGE.format(cause=cause, changes=lines)}]
        return self.llm.text("explain_change", msgs, plain, check=no_new_courses)

    # ---------- chat ----------
    def chat(self, text):
        """Natural-language entry point. Returns {"kind", "reply", ...}."""
        state = self.state()
        parsed, source = self.llm.json("parse_message", self._parse_messages(text),
                                       validate=self._validate_parsed, fallback=lambda: keyword_parse(self.kb, text))
        if parsed["intent"] == "event" and parsed.get("event"):
            out = self.handle_event(parsed["event"], confirmed=False)
            out["kind"] = "event"
            out["parsed_by"] = source
            out["event"] = parsed["event"]
            return out
        summary = build_summary(self.kb, state["profile"], state["beliefs"], state["plan"])
        if parsed["intent"] == "why" or is_why_question(text):
            history = fetch_history(self.store)
            msgs = [{"role": "system", "content": prompts.EXPLAIN_HISTORY.format(summary=summary, history=history)},
                    {"role": "user", "content": text}]
            reply, src = self.llm.text("explain_history", msgs, lambda: "Here is how your plan changed:\n" + history)
            return {"kind": "why", "reply": reply, "source": src, "parsed_by": source}
        msgs = [{"role": "system", "content": prompts.ANSWER_SIDE_QUESTION.format(summary=summary)},
                {"role": "user", "content": text}]
        reply, src = self.llm.text("answer_side_question", msgs,
                                   lambda: "I can't answer that right now (the LLM is unavailable). Your plan is unchanged:\n" + summary)
        return {"kind": "question", "reply": reply, "source": src, "parsed_by": source}

    def _parse_messages(self, text):
        system = prompts.PARSE_MESSAGE.format(skills=", ".join(sorted(self.kb.skills)),
                                              courses=", ".join(sorted(self.kb.courses)),
                                              goals=", ".join(sorted(self.kb.goals)))
        return [{"role": "system", "content": system}, {"role": "user", "content": text}]

    def _validate_parsed(self, data):
        if data.get("intent") not in ("event", "why", "question"):
            return ["intent must be event, why or question"]
        if data["intent"] == "event":
            _, problems = validate_event(self.kb, data.get("event") or {})
            return problems
        return []


SKILL_WORDS = {"data structure": "dsa_impl", "dsa": "dsa_impl", "deep learning": "dl_impl", "neural": "dl_impl",
               "machine learning": "ml_impl", "ml": "ml_impl", "programming": "programming_impl", "coding": "programming_impl",
               "algorithm": "algorithm_analysis", "robot": "robotics_systems", "iot": "iot_systems"}


def keyword_parse(kb, text):
    """Code fallback when the LLM is down: a few keyword rules. Deliberately simple."""
    low = text.lower()
    codes = [c for c in COURSE_CODE.findall(text.upper()) if c in kb.courses]
    if codes and re.search(r"don'?t want|do not want|reject|drop|remove|skip|not interested", low):
        return {"intent": "event", "event": {"type": "reject_course", "course": codes[0], "note": text[:80]}}
    if re.search(r"change (my )?goal|switch to|instead|now want", low):
        goal = "software_engineer" if re.search(r"software|developer|sde|industry|job", low) else "ms_research_robotics"
        return {"intent": "event", "event": {"type": "change_goal", "goal": goal}}
    score = re.search(r"(\d{1,3})\s*(%|percent|/\s*100)", low)
    if score and int(score.group(1)) <= 100:
        for word, skill in SKILL_WORDS.items():
            if re.search(r"\b" + re.escape(word), low):
                return {"intent": "event", "event": {"type": "test_result", "skill": skill,
                                                     "score": int(score.group(1)), "note": text[:80]}}
    return {"intent": "why" if is_why_question(text) else "question", "event": None}
