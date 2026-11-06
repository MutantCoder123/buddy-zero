"""Adaptation tests: beliefs, the 3 demo events, history, determinism, impossible requests."""
from buddy.beliefs import skill_belief
from buddy.engine import Buddy
from buddy.llm import LLM
from buddy.store import Store

from conftest import load_event


def courses(state):
    return {i["code"] for items in state["plan"]["semesters"].values() for i in items if i["code"]}


def test_grade_is_weak_evidence_for_implementation():
    grade_only = skill_belief("impl", [{"source": "graded", "score": 90}])
    assert grade_only["score"] < 60 and not grade_only["mastered"]
    # Concept skills CAN be mastered by grades alone, but the 50% prior means one grade of 90
    # gives (50 + 90) / 2 = 70 < 75. Two grades of 90 give (50 + 180) / 3 = 76.7.
    concept = skill_belief("concept", [{"source": "graded", "score": 90}] * 2)
    assert concept["mastered"]


def test_impl_mastery_needs_a_test():
    many_grades = skill_belief("impl", [{"source": "graded", "score": 100}] * 30)
    assert many_grades["score"] >= 75 and not many_grades["mastered"]


def test_conflict_flagged():
    b = skill_belief("impl", [{"source": "graded", "score": 80}, {"source": "tested", "score": 30}])
    assert b["conflict"] == {"grade": 80, "test": 30} and b["weak"]


def test_weak_check_adds_practice_and_keeps_courses(buddy):
    before = buddy.state()
    out = buddy.handle_event(load_event("1_weak_dsa_check.json"))
    after = buddy.state()
    assert out["status"] == "applied" and after["version"] == 2
    assert any(p["skill"] == "dsa_impl" for p in after["plan"]["practice"])
    assert any("Conflict on dsa_impl" in w for w in after["plan"]["warnings"])
    assert courses(after) == courses(before)  # small event -> small diff


def test_reject_elective_gives_nptel_alternative(buddy):
    buddy.handle_event(load_event("1_weak_dsa_check.json"))
    buddy.handle_event(load_event("2_reject_drone_course.json"))
    c = courses(buddy.state())
    assert "CS4207" not in c and "NOC-107106090" in c


def test_goal_change_needs_confirmation(buddy):
    out = buddy.handle_event(load_event("3_goal_to_software.json"), confirmed=False)
    assert out["status"] == "needs_confirm" and buddy.state()["version"] == 1  # nothing saved yet


def test_goal_change_keeps_evidence_and_history(buddy):
    for name in ("1_weak_dsa_check.json", "2_reject_drone_course.json", "3_goal_to_software.json"):
        buddy.handle_event(load_event(name))
    state = buddy.state()
    assert state["plan"]["goal"] == "software_engineer" and "CS4215" in courses(state)
    assert state["beliefs"]["dsa_impl"]["has_test"]          # evidence carried over
    assert "CS4207" in state["profile"]["rejected"]          # rejection still stands
    v1 = buddy.store.get_version(1)                          # old versions still readable
    assert v1["plan"]["goal"] == "ms_research_robotics"
    assert [v["version"] for v in buddy.store.versions()] == [1, 2, 3, 4]


def test_core_course_cannot_be_rejected(buddy):
    out = buddy.handle_event({"type": "reject_course", "course": "CS3202"})
    assert out["status"] == "blocked" and "core" in out["message"]
    assert buddy.state()["version"] == 1


def test_invalid_event_rejected(buddy):
    assert buddy.handle_event({"type": "test_result", "skill": "telepathy", "score": 50})["status"] == "invalid"
    assert buddy.handle_event({"type": "test_result", "skill": "dsa_impl", "score": 140})["status"] == "invalid"
    assert buddy.handle_event({"type": "add_course", "course": "CS999"})["status"] == "invalid"


def test_same_input_same_plan(kb, student):
    """Run the whole story twice on fresh databases: identical fingerprints. No LLM, so 0 tokens."""
    prints = []
    for _ in range(2):
        store = Store(":memory:")
        b = Buddy(kb, store, LLM(store, model=""))
        b.start(student)
        for name in ("1_weak_dsa_check.json", "2_reject_drone_course.json", "3_goal_to_software.json"):
            b.handle_event(load_event(name))
        prints.append([v["fingerprint"] for v in store.versions()])
    assert prints[0] == prints[1]
