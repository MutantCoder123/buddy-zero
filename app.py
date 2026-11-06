"""Streamlit UI for Buddy Zero. Run: streamlit run app.py

This file is presentation only and was written with an AI agent. All planning logic lives in
buddy/ (the same Buddy methods the CLI uses), so nothing here decides anything.
"""
import html
import json

import streamlit as st

from buddy.cli import make_buddy, read_json
from buddy.events import diff_plans
from buddy.kb import DATA_DIR

st.set_page_config(page_title="Buddy Zero", page_icon="🎓", layout="wide")

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500;12..96,700&family=Public+Sans:wght@400;500;600&display=swap');
:root { --ink:#1E2A44; --slate:#5B6478; --paper:#F6F8FB; --line:#DCE2EC;
        --add:#0F8A6B; --add-bg:#E3F4EE; --del:#B4442E; --del-bg:#F8E7E3; --warn:#9A6A10; --warn-bg:#FBF1DC; }
html, body, [class*="css"], .stMarkdown, p, li, label { font-family:'Public Sans', sans-serif; color:var(--ink); }
h1, h2, h3, .bz-title { font-family:'Bricolage Grotesque', sans-serif !important; color:var(--ink); letter-spacing:-0.01em; }
.block-container { padding-top:3.2rem; max-width:1250px; }
button[kind="primary"] p { color:#fff !important; }
.bz-title { font-size:2.6rem; font-weight:700; line-height:1.05; margin:0; }
.bz-sub { color:var(--slate); font-size:1rem; margin:.35rem 0 1.2rem 0; max-width:70ch; }
.bz-goal { display:inline-block; background:var(--ink); color:#fff; border-radius:6px; padding:.2rem .6rem; font-weight:600; font-size:.9rem; }
.bz-rail { display:flex; gap:0; margin:.5rem 0 1.4rem 0; overflow-x:auto; }
.bz-step { flex:1; min-width:150px; border-top:4px solid var(--line); padding:.55rem .7rem 0 0; }
.bz-step.on { border-top-color:var(--ink); }
.bz-step b { font-family:'Bricolage Grotesque', sans-serif; font-size:1.15rem; }
.bz-step span { display:block; color:var(--slate); font-size:.82rem; line-height:1.3; }
.bz-sem { display:grid; grid-template-columns:90px 1fr; gap:.8rem; padding:.8rem 0; border-bottom:1px solid var(--line); }
.bz-sem h4 { font-family:'Bricolage Grotesque', sans-serif; margin:0; font-size:1.05rem; }
.bz-sem h4 small { display:block; color:var(--slate); font-family:'Public Sans'; font-weight:400; font-size:.78rem; }
.bz-items { display:flex; flex-wrap:wrap; gap:.45rem; }
.bz-c { border:1px solid var(--line); background:#fff; border-radius:8px; padding:.4rem .65rem; font-size:.88rem; }
.bz-c .code { font-weight:600; margin-right:.3rem; }
.bz-c .slot { color:var(--slate); font-size:.75rem; display:block; }
.bz-c.free { border-style:dashed; color:var(--slate); background:transparent; }
.bz-c.added { border-color:var(--add); background:var(--add-bg); }
.bz-c.removed { border-color:var(--del); background:var(--del-bg); text-decoration:line-through; opacity:.8; }
.bz-c.nptel { border-left:4px solid #3D5A99; }
.bz-list { margin:.3rem 0 0 0; padding:0; list-style:none; }
.bz-list li { padding:.45rem 0; border-bottom:1px dotted var(--line); font-size:.9rem; }
.bz-list li.added { color:var(--add); } .bz-list li.removed { color:var(--del); text-decoration:line-through; }
.bz-warn { background:var(--warn-bg); color:var(--warn); border-radius:8px; padding:.6rem .8rem; margin:.4rem 0; font-size:.9rem; }
.bz-skill { margin:.55rem 0; }
.bz-skill .top { display:flex; justify-content:space-between; font-size:.85rem; }
.bz-skill .top em { color:var(--slate); font-style:normal; font-size:.78rem; }
.bz-bar { position:relative; height:10px; background:#E9EDF3; border-radius:5px; margin-top:.25rem; }
.bz-bar .fill { position:absolute; left:0; top:0; bottom:0; border-radius:5px; background:var(--ink); }
.bz-bar .fill.weak { background:var(--del); } .bz-bar .fill.unknown { background:repeating-linear-gradient(45deg,#C9D1DE 0 4px,#E9EDF3 4px 8px); } .bz-bar .fill.mastered { background:var(--add); }
.bz-bar .tick { position:absolute; top:-3px; bottom:-3px; width:2px; background:var(--slate); opacity:.45; }
.bz-flag { color:var(--warn); font-weight:600; font-size:.75rem; margin-left:.3rem; }
.bz-reason { font-size:.84rem; color:var(--slate); margin:.15rem 0 .6rem 0; }
.bz-h { font-family:'Bricolage Grotesque', sans-serif; font-weight:700; font-size:1.2rem; margin:1.2rem 0 .3rem 0; }
@media (max-width: 700px) { .bz-sem { grid-template-columns:1fr; } .bz-title { font-size:1.8rem; } }
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


@st.cache_resource
def get_buddy():
    buddy = make_buddy()
    if buddy.state() is None:
        buddy.start(read_json(DATA_DIR / "student.json"))
    return buddy


buddy = get_buddy()
kb = buddy.kb
student = read_json(DATA_DIR / "student.json")
EVENT_FILES = sorted((DATA_DIR / "events").glob("*.json"))
e = html.escape


def event_label(v):
    p = v["event_payload"]
    kind = v["event_kind"]
    if kind == "init":
        return "First plan from grades"
    if kind == "test_result":
        return f"Hands-on check: {p['skill']} {p['score']:g}%"
    if kind == "reject_course":
        return f"Rejected {p['course']}"
    if kind == "change_goal":
        return f"Goal → {kb.goals[p['goal']]['label']}"
    if kind == "grade":
        return f"Grade {p['grade']} in {p['course']}"
    return kind.replace("_", " ")


def course_cell(item, cls=""):
    if not item["code"]:
        return f'<div class="bz-c free"><span class="slot">{e(item["slot"])}</span>your choice</div>'
    c = kb.courses[item["code"]]
    extra = " nptel" if c["kind"] == "nptel" else ""
    slot = "core" if item["slot"] == "core" else item["slot"]
    return (f'<div class="bz-c {cls}{extra}" title="{e(c["ltpc"])} · source p{c["source"].get("page", "-")}">'
            f'<span class="slot">{e(slot)} · {c["credits"]:g} cr</span>'
            f'<span class="code">{e(item["code"])}</span>{e(c["title"])}</div>')


def render_plan(plan, previous):
    prev_codes = set()
    if previous:
        prev_codes = {i["code"] for items in previous["semesters"].values() for i in items if i["code"]}
    new_codes = {i["code"] for items in plan["semesters"].values() for i in items if i["code"]}
    names = {"6": "Jan–May 2027", "7": "Jul–Nov 2027", "8": "Jan–May 2028"}
    rows = []
    for sem, items in sorted(plan["semesters"].items()):
        cells = [course_cell(i, "added" if previous and i["code"] and i["code"] not in prev_codes else "") for i in items]
        if previous:
            for pi in previous["semesters"].get(sem, []):
                if pi["code"] and pi["code"] not in new_codes:
                    cells.append(course_cell(pi, "removed"))
        rows.append(f'<div class="bz-sem"><h4>Sem {sem}<small>{names.get(sem, "")}</small></h4>'
                    f'<div class="bz-items">{"".join(cells)}</div></div>')
    st.markdown("".join(rows), unsafe_allow_html=True)

    def listed(key, fmt):
        old = {fmt(x) for x in previous[key]} if previous else set()
        new = [fmt(x) for x in plan[key]]
        lis = [f'<li class="{"added" if previous and n not in old else ""}">{n}</li>' for n in new]
        lis += [f'<li class="removed">{o}</li>' for o in sorted(old - set(new))]
        return f'<ul class="bz-list">{"".join(lis) or "<li>Nothing here right now.</li>"}</ul>'

    c1, c2 = st.columns(2)
    with c1:
        st.markdown('<div class="bz-h">Practice and checks</div>', unsafe_allow_html=True)
        practice = listed("practice", lambda p: f'Practise <b>{e(p["skill"])}</b>: <a href="{e(p["url"])}" target="_blank">{e(p["title"])}</a>')
        checks = listed("checks", lambda c: f'Hands-on check <b>{e(c["skill"])}</b>: {e(c["why"])}')
        st.markdown(practice + checks, unsafe_allow_html=True)
    with c2:
        st.markdown('<div class="bz-h">Milestones</div>', unsafe_allow_html=True)
        st.markdown(listed("milestones", lambda m: f'<b>{e(m["when"])}</b>: {e(m["what"])}'), unsafe_allow_html=True)
    for w in plan["warnings"]:
        st.markdown(f'<div class="bz-warn">{e(w)}</div>', unsafe_allow_html=True)
    if plan["reasons"]:
        with st.expander("Why these electives? (reasons written by code, not the LLM)"):
            for r in plan["reasons"]:
                st.markdown(f"**{r['item']}**: {r['because']}")


def render_skills(state):
    goal = kb.goals[state["profile"]["goal"]]
    out = []
    for s in sorted(goal["required"], key=lambda s: state["beliefs"][s]["score"]):
        b = state["beliefs"][s]
        cls = "unknown" if b["evidence_count"] == 0 else ("mastered" if b["mastered"] else ("weak" if b["weak"] else ""))
        kind = kb.skills[s]["kind"]
        note = "no evidence yet" if b["evidence_count"] == 0 else f'{b["evidence_count"]} evidence' + (" · tested" if b["has_test"] else "")
        flag = '<span class="bz-flag">grade vs test conflict</span>' if b["conflict"] else ""
        out.append(f'<div class="bz-skill"><div class="top"><span>{e(kb.skills[s]["label"])} '
                   f'<em>({kind})</em>{flag}</span><span><b>{b["score"]:g}%</b></span></div>'
                   f'<div class="bz-bar"><div class="fill {cls}" style="width:{b["score"]}%"></div>'
                   f'<div class="tick" style="left:50%"></div><div class="tick" style="left:75%"></div></div>'
                   f'<div class="top"><em>{note}</em></div></div>')
    st.markdown("".join(out), unsafe_allow_html=True)
    st.caption("Ticks at 50% (weak below) and 75% (mastered). Hatched = no evidence yet (the 50% prior). Implementation skills also need a hands-on check to count as mastered. "
               "Thresholds are assumptions for this build, not fitted to data.")


# ---------------- sidebar: drive the story ----------------
with st.sidebar:
    st.markdown("### Try an event")
    st.caption("The three demo events, the same JSON files the CLI and the tests use.")
    for path in EVENT_FILES:
        ev = read_json(path)
        label = {"test_result": "Weak hands-on DS check (30%)", "reject_course": "Reject CS4207 Drone Data Processing",
                 "change_goal": "Change goal to software role"}.get(ev["type"], path.stem)
        if st.button(label, key=path.name, use_container_width=True):
            out = buddy.handle_event(ev, confirmed=True)
            st.session_state["last"] = out
            st.session_state.pop("pick", None)
    if st.button("Try to drop core CS3202", use_container_width=True):
        st.session_state["last"] = buddy.handle_event({"type": "reject_course", "course": "CS3202"})
    st.divider()
    if st.button("Start over", type="primary", use_container_width=True):
        buddy.start(student)
        st.session_state.clear()
        st.rerun()
    st.caption("LLM: " + (buddy.llm.model if buddy.llm.enabled else "off (code fallbacks only)"))

# ---------------- header ----------------
state = buddy.state()
versions = buddy.store.versions()
st.markdown(f'<div class="bz-title">Buddy Zero</div>'
            f'<div class="bz-sub">{e(student["name"])} · {e(student["programme"])} · semester {student["current_semester"]}. '
            f'{e(student["complication"])}</div>'
            f'<span class="bz-goal">Goal: {e(kb.goals[state["profile"]["goal"]]["label"])}</span>', unsafe_allow_html=True)

if "last" in st.session_state:
    last = st.session_state["last"]
    (st.success if last["status"] == "applied" else st.warning)(last["message"])

tab_plan, tab_chat, tab_hist, tab_tok = st.tabs(["Plan", "Chat", "History", "LLM tokens"])

with tab_plan:
    pick = st.session_state.get("pick", len(versions))
    pick = min(pick, len(versions))
    rail = "".join(f'<div class="bz-step {"on" if v["version"] <= pick else ""}"><b>v{v["version"]}</b>'
                   f'<span>{e(event_label(v))}</span></div>' for v in versions)
    st.markdown(f'<div class="bz-rail">{rail}</div>', unsafe_allow_html=True)
    if len(versions) > 1:
        pick = st.select_slider("Show plan version", options=[v["version"] for v in versions], value=pick,
                                format_func=lambda n: f"v{n}")
        st.session_state["pick"] = pick
    shown = buddy.store.get_version(pick)
    previous = buddy.store.get_version(pick - 1)["plan"] if pick > 1 else None
    left, right = st.columns([3, 2], gap="large")
    with left:
        st.markdown(f'<div class="bz-h">Plan v{pick}</div>', unsafe_allow_html=True)
        if previous:
            st.caption("Green = added since the previous version, struck through = removed.")
        render_plan(shown["plan"], previous)
    with right:
        st.markdown('<div class="bz-h">What the buddy believes now</div>', unsafe_allow_html=True)
        render_skills(state)

with tab_chat:
    st.caption("Report a result, reject a course, change your goal, ask why your plan changed, or ask a side question.")
    log = st.session_state.setdefault("chat", [])
    for role, text in log:
        st.chat_message(role).write(text)
    pending = st.session_state.get("pending")
    if pending:
        st.info(pending["message"])
        for c in pending["diff"]:
            st.write(f"- {c['change']}: {c['item']} ({c['because']})")
        a, b = st.columns(2)
        if a.button("Confirm change", type="primary"):
            out = buddy.handle_event(pending["event"], confirmed=True)
            log.append(("assistant", out["message"]))
            st.session_state.pop("pending")
            st.rerun()
        if b.button("Keep my current plan"):
            log.append(("assistant", "OK, nothing changed."))
            st.session_state.pop("pending")
            st.rerun()
    msg = st.chat_input("e.g. I scored 30% on the data-structures check")
    if msg:
        log.append(("user", msg))
        st.session_state.pop("pick", None)
        out = buddy.chat(msg)
        if out.get("status") == "needs_confirm":
            st.session_state["pending"] = out
        else:
            log.append(("assistant", out.get("reply") or out.get("message")))
        st.rerun()

with tab_hist:
    st.caption("Nothing is overwritten: every version is a snapshot that points to the event that caused it.")
    for v in reversed(versions):
        with st.expander(f"v{v['version']} · {event_label(v)} · {v['created_at']}", expanded=v["version"] == len(versions)):
            st.write(v["message"])
            for c in v["diff"]:
                st.write(f"- **{c['change']}** {c['item']} ← {c['because']}")
            st.code(json.dumps(v["event_payload"]), language="json")
    blocked = [x for x in buddy.store.events() if x["kind"].startswith("blocked_")]
    if blocked:
        st.markdown("**Refused requests** (logged, plan unchanged)")
        for x in blocked:
            st.write(f"- {x['kind']}: {x['payload']}")

with tab_tok:
    rows = buddy.store.token_summary()
    if rows:
        st.dataframe(rows, use_container_width=True, hide_index=True)
        st.caption("Averages per call type. Cached calls cost no new tokens. 'estimated' means the provider sent no usage.")
    else:
        st.info("No LLM calls yet. Set LLM_MODEL and LLM_API_KEY in .env, then use the Chat tab.")
