"""Rule checker: is a plan valid under the KB and the real IIT Patna rules?

Why this exists: the mini-PS says rule checks and credit maths live in code, not in the LLM.
The planner calls this on every plan it makes, and the tests feed it deliberately bad plans.
Each violation names the rule it breaks, so the student (and the reviewer) can see why.

Plan format (made by planner.py):
  {"semesters": {"6": [{"slot": "core", "code": "CS3202"}, {"slot": "DE-I", "code": "CS3205"}, ...]}, ...}
  A slot with "code": None is a free choice the buddy leaves to the student.
  Slot "EXTRA" is an overload course (rule R-OVERLOAD).
"""


def check_plan(kb, profile, plan):
    """Return a list of {"rule", "message"} dicts. Empty list = plan is valid."""
    v = []
    done = set(profile["completed"]) | set(profile["in_progress"])
    seen = set()
    taken_before = set(done)   # courses finished before the semester being checked
    nptel_credits = 0.0
    cap = kb.rules["R-COURSE-CAP"]["check"]
    overload = kb.rules["R-OVERLOAD"]["check"]

    for sem in sorted(plan["semesters"], key=int):
        layout = kb.programme["semesters"].get(sem)
        if layout is None:
            v.append({"rule": "PROGRAMME", "message": f"semester {sem} is not a semester we plan"})
            continue
        items = [i for i in plan["semesters"][sem] if i.get("code")]
        codes = [i["code"] for i in items]
        slot_names = {s["slot"]: s for s in layout["slots"]}

        for core in layout["core"]:
            if core not in codes:
                v.append({"rule": "CORE", "message": f"semester {sem}: core course {core} is missing"})

        extras = 0
        for item in items:
            code, slot = item["code"], item["slot"]
            if code not in kb.courses:
                v.append({"rule": "KB", "message": f"{code} is not a known course"})
                continue
            course = kb.courses[code]
            if code in seen:
                v.append({"rule": "DUPLICATE", "message": f"{code} appears twice in the plan"})
            seen.add(code)
            if code in done:
                v.append({"rule": "ALREADY-TAKEN", "message": f"{code} is already completed or in progress"})
            if code in profile.get("rejected", []):
                v.append({"rule": "REJECTED", "message": f"{code} was rejected by the student"})

            if slot == "core":
                if code not in layout["core"]:
                    v.append({"rule": "SLOT", "message": f"{code} is not a core course of semester {sem}"})
            elif slot == "EXTRA":
                extras += 1
            elif slot in slot_names:
                if course["kind"] == "nptel":
                    pass  # NPTEL may fill an elective slot (checked below)
                elif code not in slot_names[slot]["options"]:
                    v.append({"rule": "SLOT", "message": f"{code} is not an option for {slot}"})
            else:
                v.append({"rule": "SLOT", "message": f"semester {sem} has no slot '{slot}'"})

            if course["kind"] == "nptel":
                nptel_credits += course["credits"]
                if slot == "core":
                    v.append({"rule": "R-NPTEL", "message": f"{code}: NPTEL cannot replace a core course"})

            for p in course["prereqs"]:
                if p not in taken_before:
                    v.append({"rule": "PREREQ", "message": f"{code} needs {p} first (prerequisite inferred from the curriculum order)"})

        if extras:
            if profile["cpi"] < overload["min_cpi_for_extra"]:
                v.append({"rule": "R-OVERLOAD", "message": f"semester {sem}: an extra course needs CPI >= {overload['min_cpi_for_extra']} (yours is {profile['cpi']})"})
            if extras > overload["max_extra_courses"]:
                v.append({"rule": "R-OVERLOAD", "message": f"semester {sem}: at most {overload['max_extra_courses']} extra course"})

        lectures = layout["other_lecture_courses"] + sum(1 for c in codes if c in kb.courses and kb.is_lecture(c))
        # Free-choice elective slots still become a lecture course in the real timetable.
        lectures += sum(1 for i in plan["semesters"][sem] if not i.get("code") and i["slot"] != "core")
        labs = kb.programme["lab_courses_fixed"][sem] + sum(1 for c in codes if c in kb.courses and not kb.is_lecture(c))
        if lectures > cap["max_lecture_courses"]:
            v.append({"rule": "R-COURSE-CAP", "message": f"semester {sem}: {lectures} lecture courses (max {cap['max_lecture_courses']})"})
        if labs > cap["max_lab_courses"]:
            v.append({"rule": "R-COURSE-CAP", "message": f"semester {sem}: {labs} lab courses (max {cap['max_lab_courses']})"})

        taken_before |= set(codes)

    max_nptel = kb.rules["R-NPTEL"]["check"]["max_nptel_credits"]
    if nptel_credits > max_nptel:
        v.append({"rule": "R-NPTEL", "message": f"{nptel_credits:g} NPTEL credits (UG max {max_nptel})"})
    return v
