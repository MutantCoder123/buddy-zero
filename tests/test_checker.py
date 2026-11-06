"""Bad-plan tests: each plan below breaks one rule, and the checker must catch exactly that rule."""
import copy

import pytest

from buddy.beliefs import all_beliefs
from buddy.checker import check_plan
from buddy.planner import build_plan


@pytest.fixture
def profile(student):
    return {"goal": student["goal"], "completed": student["completed"], "in_progress": student["in_progress"],
            "rejected": [], "cpi": student["cpi"]}


@pytest.fixture
def good_plan(kb, profile):
    return build_plan(kb, profile, all_beliefs(kb, []))


def rules_broken(kb, profile, plan):
    return {v["rule"] for v in check_plan(kb, profile, plan)}


def test_planner_output_is_valid(kb, profile, good_plan):
    assert check_plan(kb, profile, good_plan) == []


def test_unknown_course(kb, profile, good_plan):
    good_plan["semesters"]["7"][0]["code"] = "CS9999"
    assert "KB" in rules_broken(kb, profile, good_plan)


def test_missing_core_course(kb, profile, good_plan):
    good_plan["semesters"]["6"] = [i for i in good_plan["semesters"]["6"] if i["code"] != "CS3202"]
    assert "CORE" in rules_broken(kb, profile, good_plan)


def test_course_already_completed(kb, profile, good_plan):
    good_plan["semesters"]["7"][0]["code"] = "CS1201"
    assert "ALREADY-TAKEN" in rules_broken(kb, profile, good_plan)


def test_missing_prerequisite(kb, profile, good_plan):
    profile = {**profile, "in_progress": ["CS3103"]}  # CS3101 (prereq of CS4215) no longer taken
    good_plan["semesters"]["8"] = [{"slot": "DE-IV", "code": "CS4203"}, {"slot": "DE-V", "code": "CS4215"}]
    assert "PREREQ" in rules_broken(kb, profile, good_plan)


def test_rejected_course_in_plan(kb, profile, good_plan):
    profile = {**profile, "rejected": ["CS4207"]}
    assert "REJECTED" in rules_broken(kb, profile, good_plan)


def test_course_in_wrong_slot(kb, profile, good_plan):
    good_plan["semesters"]["6"].append({"slot": "DE-I", "code": "CS4202"})
    assert "SLOT" in rules_broken(kb, profile, good_plan)


def test_nptel_cannot_replace_core(kb, profile, good_plan):
    good_plan["semesters"]["6"].append({"slot": "core", "code": "NOC-107106090"})
    assert "R-NPTEL" in rules_broken(kb, profile, good_plan)


def test_nptel_credit_limit(kb, profile, good_plan):
    kb = copy.deepcopy(kb)
    kb.courses["NOC-107106090"]["credits"] = 9  # more than the 8-credit UG limit
    good_plan["semesters"]["7"][0]["code"] = "NOC-107106090"
    assert "R-NPTEL" in rules_broken(kb, profile, good_plan)


def test_course_count_cap(kb, profile, good_plan):
    for code in ("CS3207", "CS4202", "CS4215"):
        good_plan["semesters"]["6"].append({"slot": "EXTRA", "code": code})
    assert "R-COURSE-CAP" in rules_broken(kb, {**profile, "cpi": 9.0}, good_plan)


def test_overload_needs_cpi_8(kb, profile, good_plan):
    good_plan["semesters"]["6"].append({"slot": "EXTRA", "code": "CS3207"})
    assert "R-OVERLOAD" in rules_broken(kb, profile, good_plan)          # CPI 7.6
    assert "R-OVERLOAD" not in rules_broken(kb, {**profile, "cpi": 8.2}, good_plan)


def test_duplicate_course(kb, profile, good_plan):
    good_plan["semesters"]["7"][0]["code"] = "CS3205"
    assert "DUPLICATE" in rules_broken(kb, profile, good_plan)
