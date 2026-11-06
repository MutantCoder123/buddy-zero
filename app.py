"""Streamlit UI for Buddy Zero. Run: streamlit run app.py

This file is presentation only and was written with an AI agent. Every number and decision on
screen comes from buddy/ (the same Buddy methods the CLI and the tests use); this file only
reads the store and draws it. The one thing it runs on its own is a replay in a throw-away
in-memory store, to show that the stored fingerprints can be reproduced.
"""
import html
import json

import streamlit as st

from buddy import beliefs as B
from buddy.beliefs import all_beliefs
from buddy.checker import check_plan
from buddy.cli import make_buddy, read_json
from buddy.context import build_summary, fetch_history
from buddy.engine import Buddy
from buddy.events import NEEDS_CONFIRM, Event, diff_plans
from buddy.kb import DATA_DIR
from buddy.llm import LLM
from buddy.store import Store

st.set_page_config(page_title="Buddy Zero", page_icon="🎓", layout="wide")

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500;12..96,700&family=Public+Sans:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');
:root { --ink:#1E2A44; --slate:#5B6478; --paper:#F6F8FB; --line:#DCE2EC;
        --add:#0F8A6B; --add-bg:#E3F4EE; --del:#B4442E; --del-bg:#F8E7E3; --warn:#9A6A10; --warn-bg:#FBF1DC;
        --ev:#3D5A99; --ev-bg:#E8EDF8; }
html, body, [class*="css"], .stMarkdown, p, li, label { font-family:'Public Sans', sans-serif; color:var(--ink); }
h1, h2, h3, .bz-title, .bz-h { font-family:'Bricolage Grotesque', sans-serif !important; color:var(--ink); letter-spacing:-0.01em; }
code, .mono { font-family:'JetBrains Mono', monospace !important; font-size:.8em; }
.block-container { padding-top:3.2rem; max-width:1320px; }
button[kind="primary"] p { color:#fff !important; }
a { color:var(--ev); }

.bz-top { display:grid; grid-template-columns: minmax(0,1.5fr) minmax(0,1fr); gap:1.6rem; align-items:end; margin-bottom:1rem; }
.bz-title { font-size:2.7rem; font-weight:700; line-height:1.02; margin:0; }
.bz-sub { color:var(--slate); font-size:.98rem; margin:.4rem 0 0 0; max-width:68ch; line-height:1.45; }
.bz-who { border:1px solid var(--line); border-radius:12px; padding:.8rem 1rem; background:#fff; }
.bz-who .row { display:flex; justify-content:space-between; gap:.6rem; font-size:.86rem; padding:.18rem 0; }
.bz-who .row span:first-child { color:var(--slate); }
.bz-goal { display:inline-block; background:var(--ink); color:#fff !important; border-radius:6px; padding:.12rem .55rem; font-weight:600; font-size:.84rem; }
.bz-pill { display:inline-block; border-radius:999px; padding:.05rem .5rem; font-size:.76rem; font-weight:600; margin:0 .2rem .2rem 0; }
.bz-pill.del { background:var(--del-bg); color:var(--del); } .bz-pill.add { background:var(--add-bg); color:var(--add); }
.bz-pill.ev { background:var(--ev-bg); color:var(--ev); } .bz-pill.warn { background:var(--warn-bg); color:var(--warn); }
.bz-pill.mute { background:var(--paper); color:var(--slate); border:1px solid var(--line); }

/* timeline of events and versions */
.bz-line { display:flex; flex-wrap:wrap; row-gap:.6rem; align-items:stretch; margin:.4rem 0 .2rem 0; padding-bottom:.3rem; }
.bz-node { min-width:150px; flex:1; position:relative; padding:1.35rem .7rem 0 0; }
.bz-node::before { content:""; position:absolute; top:.55rem; left:0; right:0; height:3px; background:var(--line); }
.bz-node::after { content:""; position:absolute; top:.2rem; left:0; width:13px; height:13px; border-radius:50%; background:#fff; border:3px solid var(--ink); }
.bz-node.sel::after { background:var(--ink); box-shadow:0 0 0 4px #1E2A4422; }
.bz-node.refused::after { border-color:var(--del); border-style:dashed; }
.bz-node.refused b { color:var(--del); }
.bz-node b { font-family:'Bricolage Grotesque', sans-serif; font-size:1.1rem; }
.bz-node span { display:block; font-size:.8rem; color:var(--slate); line-height:1.3; }
.bz-node .fp { font-family:'JetBrains Mono', monospace; font-size:.68rem; color:#8A93A6; margin-top:.15rem; }

/* pipeline trace */
.bz-step { display:grid; grid-template-columns:2.2rem minmax(0,1fr); gap:.9rem; padding:.85rem 0; border-bottom:1px solid var(--line); }
.bz-step .n { width:2.1rem; height:2.1rem; border-radius:50%; background:var(--ink); color:#fff; display:flex; align-items:center; justify-content:center;
              font-family:'Bricolage Grotesque', sans-serif; font-weight:700; }
.bz-step.quiet .n { background:#fff; color:var(--slate); border:2px solid var(--line); }
.bz-step h5 { margin:0; font-family:'Bricolage Grotesque', sans-serif; font-size:1.08rem; display:flex; gap:.6rem; align-items:baseline; flex-wrap:wrap; }
.bz-step h5 code { background:var(--paper); border:1px solid var(--line); border-radius:5px; padding:.05rem .35rem; color:var(--ev); font-weight:500; }
.bz-step .what { color:var(--slate); font-size:.86rem; margin:.2rem 0 .5rem 0; max-width:78ch; line-height:1.45; }
.bz-step .body { font-size:.88rem; }
.bz-json { font-family:'JetBrains Mono', monospace; font-size:.76rem; background:var(--paper); border:1px solid var(--line); border-radius:8px; padding:.5rem .7rem; white-space:pre-wrap; word-break:break-word; }
.bz-tbl { border-collapse:collapse; width:100%; font-size:.84rem; }
.bz-tbl th { text-align:left; color:var(--slate); font-weight:600; font-size:.76rem; border-bottom:1px solid var(--line); padding:.3rem .5rem .3rem 0; }
.bz-tbl td { border-bottom:1px dotted var(--line); padding:.35rem .5rem .35rem 0; vertical-align:top; }
.bz-tbl td.num { font-variant-numeric:tabular-nums; text-align:right; }
.bz-chg { padding:.3rem 0; border-bottom:1px dotted var(--line); font-size:.88rem; }
.bz-chg .tag { display:inline-block; min-width:4.6rem; font-weight:700; font-size:.74rem; }
.bz-chg.added .tag { color:var(--add); } .bz-chg.removed .tag { color:var(--del); } .bz-chg.warning .tag { color:var(--warn); }
.bz-chg .why { color:var(--slate); font-size:.8rem; display:block; margin-left:4.9rem; }
.bz-rules { display:flex; flex-wrap:wrap; gap:.3rem; }
.bz-rule { border:1px solid var(--add); color:var(--add); background:var(--add-bg); border-radius:6px; padding:.1rem .45rem; font-size:.76rem; font-weight:600; }
.bz-rule.bad { border-color:var(--del); color:var(--del); background:var(--del-bg); }
.bz-arrow { color:var(--slate); padding:0 .25rem; }

/* plan board */
.bz-sem { display:grid; grid-template-columns:92px minmax(0,1fr); gap:.8rem; padding:.8rem 0; border-bottom:1px solid var(--line); }
.bz-sem h4 { font-family:'Bricolage Grotesque', sans-serif; margin:0; font-size:1.05rem; }
.bz-sem h4 small { display:block; color:var(--slate); font-family:'Public Sans'; font-weight:400; font-size:.76rem; }
.bz-items { display:flex; flex-wrap:wrap; gap:.45rem; }
.bz-c { border:1px solid var(--line); background:#fff; border-radius:8px; padding:.4rem .65rem; font-size:.86rem; max-width:300px; }
.bz-c .code { font-weight:700; margin-right:.3rem; }
.bz-c .slot { color:var(--slate); font-size:.72rem; display:block; }
.bz-c.free { border-style:dashed; color:var(--slate); background:transparent; }
.bz-c.added { border-color:var(--add); background:var(--add-bg); }
.bz-c.removed { border-color:var(--del); background:var(--del-bg); text-decoration:line-through; opacity:.8; }
.bz-c.nptel { border-left:4px solid var(--ev); }
.bz-list { margin:.3rem 0 0 0; padding:0; list-style:none; }
.bz-list li { padding:.42rem 0; border-bottom:1px dotted var(--line); font-size:.88rem; }
.bz-list li.added { color:var(--add); } .bz-list li.removed { color:var(--del); text-decoration:line-through; }
.bz-warn { background:var(--warn-bg); color:var(--warn); border-radius:8px; padding:.55rem .8rem; margin:.4rem 0; font-size:.88rem; }
.bz-h { font-weight:700; font-size:1.2rem; margin:1.1rem 0 .35rem 0; }
.bz-note { color:var(--slate); font-size:.82rem; margin:.1rem 0 .6rem 0; max-width:80ch; }

/* beliefs */
.bz-skill { margin:.5rem 0; }
.bz-skill .top { display:flex; justify-content:space-between; font-size:.84rem; gap:.5rem; }
.bz-skill .top em { color:var(--slate); font-style:normal; font-size:.76rem; }
.bz-bar { position:relative; height:10px; background:#E9EDF3; border-radius:5px; margin-top:.25rem; }
.bz-bar .fill { position:absolute; left:0; top:0; bottom:0; border-radius:5px; background:var(--ink); }
.bz-bar .fill.weak { background:var(--del); } .bz-bar .fill.unknown { background:repeating-linear-gradient(45deg,#C9D1DE 0 4px,#E9EDF3 4px 8px); }
.bz-bar .fill.mastered { background:var(--add); }
.bz-bar .ghost { position:absolute; top:-3px; bottom:-3px; width:3px; background:var(--warn); border-radius:2px; }
.bz-bar .tick { position:absolute; top:-3px; bottom:-3px; width:2px; background:var(--slate); opacity:.4; }
.bz-flag { color:var(--warn); font-weight:700; font-size:.72rem; margin-left:.3rem; }
.bz-grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(230px, 1fr)); gap:.6rem 1rem; }
.bz-spark { border:1px solid var(--line); border-radius:10px; padding:.5rem .65rem .3rem; background:#fff; }
.bz-spark .t { display:flex; justify-content:space-between; font-size:.8rem; gap:.4rem; }
.bz-spark .t b { font-variant-numeric:tabular-nums; }
.bz-spark .k { color:var(--slate); font-size:.7rem; }

/* how it works */
.bz-flow { display:flex; flex-wrap:wrap; gap:.4rem; align-items:center; margin:.4rem 0 1rem 0; }
.bz-flow div { border:1px solid var(--line); border-radius:8px; padding:.35rem .6rem; font-size:.82rem; background:#fff; }
.bz-flow div small { display:block; font-family:'JetBrains Mono', monospace; font-size:.68rem; color:var(--ev); }
.bz-flow span { color:var(--slate); }
.bz-quote { border-left:3px solid var(--ev); padding:.3rem .8rem; color:var(--ink); font-size:.86rem; background:var(--paper); margin:.3rem 0; }
@media (max-width: 800px) { .bz-top { grid-template-columns:1fr; } .bz-sem { grid-template-columns:1fr; } .bz-title { font-size:1.9rem; } }
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)
e = html.escape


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
SEM_NAMES = {"6": "Jan–May 2027", "7": "Jul–Nov 2027", "8": "Jan–May 2028"}
SOURCE_LABEL = {"graded": "course grade", "tested": "hands-on check", "self_declared": "self-declared"}


# ---------------- reading the store ----------------
def evidence_rows():
    """Every evidence row with the event that added it (append-only table)."""
    rows = buddy.store.db.execute("SELECT event_seq, skill, source, score, ref FROM evidence ORDER BY id").fetchall()
    return [dict(r) for r in rows]


def beliefs_at(rows, seq):
    """Beliefs exactly as they were right after event `seq` (only evidence up to that event)."""
    return all_beliefs(kb, [r for r in rows if r["event_seq"] <= seq])


def goal_label(g):
    return kb.goals[g]["label"]


def event_label(kind, p):
    if kind == "init":
        return "First plan from grades"
    if kind == "test_result":
        return f"Hands-on check: {p['skill']} {p['score']:g}%"
    if kind == "self_declared":
        return f"Self-assessed {p['skill']} {p['score']:g}%"
    if kind == "reject_course":
        return f"Rejected {p['course']}"
    if kind == "undo_reject":
        return f"Un-rejected {p['course']}"
    if kind == "change_goal":
        return f"Goal → {goal_label(p['goal'])}"
    if kind == "grade":
        return f"Grade {p['grade']} in {p['course']}"
    if kind.startswith("blocked_"):
        what = p.get("course") or p.get("skill") or ""
        return f"Refused: {kind[8:].replace('_', ' ')} {what}"
    return kind.replace("_", " ")


def changes_html(diff):
    if not diff:
        return '<div class="bz-note">Nothing changed in the plan.</div>'
    out = []
    for c in diff:
        out.append(f'<div class="bz-chg {e(c["change"])}"><span class="tag">{e(c["change"])}</span>{e(c["item"])}'
                   f'<span class="why">because {e(c["because"])}</span></div>')
    return "".join(out)


def json_block(obj):
    return f'<div class="bz-json">{e(json.dumps(obj, indent=1, ensure_ascii=False))}</div>'


def status_of(b):
    if b["evidence_count"] == 0:
        return "unknown"
    return "mastered" if b["mastered"] else ("weak" if b["weak"] else "ok")


# ---------------- actions ----------------
def submit(ev):
    """Send an event through the engine. Goal changes stop for confirmation first."""
    st.session_state.pop("pick", None)
    if ev.get("type") in NEEDS_CONFIRM:
        out = buddy.handle_event(ev, confirmed=False)
        if out["status"] == "needs_confirm":
            st.session_state["pending"] = {**out, "event": ev}
            return
    else:
        out = buddy.handle_event(ev, confirmed=True)
    st.session_state["last"] = out


def replay_fingerprints():
    """Rebuild every version from the event log in a fresh in-memory store, LLM off."""
    mem = Store(":memory:")
    fresh = Buddy(kb, mem, LLM(mem, model=""))
    fresh.start(student)
    for ev in buddy.store.events():
        if ev["kind"] == "init" or ev["kind"].startswith("blocked_"):
            continue
        fresh.handle_event(ev["payload"], confirmed=True)
    return {v["version"]: v["fingerprint"] for v in mem.versions()}


# ---------------- sidebar: drive the story ----------------
with st.sidebar:
    st.markdown("### Demo story")
    st.caption("The three demo events: the same JSON files the CLI and the tests use. Press them in order.")
    labels = {"test_result": "1 · Weak hands-on DS check (30%)", "reject_course": "2 · Reject CS4207 Drone Data Processing",
              "change_goal": "3 · Change goal to software role"}
    for path in EVENT_FILES:
        ev = read_json(path)
        if st.button(labels.get(ev["type"], path.stem), key=path.name, width="stretch"):
            submit(ev)
            st.rerun()
    if st.button("Try to drop core CS3202 (refused)", width="stretch"):
        submit({"type": "reject_course", "course": "CS3202"})
        st.rerun()

    st.markdown("### Make your own event")
    types = list(Event.model_fields["type"].annotation.__args__)
    t = st.selectbox("Event type", types, format_func=lambda x: x.replace("_", " "))
    ev = {"type": t}
    if t in ("test_result", "self_declared"):
        ev["skill"] = st.selectbox("Skill", sorted(kb.skills), format_func=lambda s: f"{s} · {kb.skills[s]['label']}")
        ev["score"] = st.slider("Score (%)", 0, 100, 40)
    elif t == "grade":
        ev["course"] = st.selectbox("Course", sorted(kb.courses), format_func=lambda c: f"{c} {kb.courses[c]['title']}")
        ev["grade"] = st.selectbox("Grade", list(kb.grade_points))
    elif t in ("reject_course", "undo_reject"):
        ev["course"] = st.selectbox("Course", sorted(kb.courses), format_func=lambda c: f"{c} {kb.courses[c]['title']}")
    elif t == "change_goal":
        ev["goal"] = st.selectbox("New goal", sorted(kb.goals), format_func=goal_label)
    note = st.text_input("Note (optional, max 200 chars)")
    if note:
        ev["note"] = note
    if st.button("Send event", width="stretch"):
        submit(ev)
        st.rerun()

    st.divider()
    if st.button("Start over", type="primary", width="stretch"):
        buddy.start(student)
        st.session_state.clear()
        st.rerun()
    st.caption("LLM: " + (buddy.llm.model if buddy.llm.enabled else "off (code fallbacks only)"))
    st.caption("UI built with an AI agent. All logic is in buddy/.")


# ---------------- data for this run ----------------
state = buddy.state()
versions = buddy.store.versions()
events = buddy.store.events()
ev_rows = evidence_rows()
by_num = {v["version"]: v for v in versions}
latest = versions[-1]["version"]
pick = st.session_state.get("pick", latest)
pick = pick if pick in by_num else latest
shown = by_num[pick]
prev = by_num.get(pick - 1)
prof = shown["profile"]

# ---------------- header ----------------
rej = "".join(f'<span class="bz-pill del">{e(c)}</span>' for c in prof.get("rejected", [])) or '<span class="bz-pill mute">none</span>'
st.markdown(
    f'<div class="bz-top"><div><div class="bz-title">Buddy Zero</div>'
    f'<div class="bz-sub">A study buddy that keeps a semester plan in step with what it learns about the student. '
    f'Each event is turned into evidence, beliefs and a new plan by code, saved as a new version, and never overwrites the old one.</div></div>'
    f'<div class="bz-who">'
    f'<div class="row"><span>Student</span><b>{e(student["name"])} · {e(student["programme"])}</b></div>'
    f'<div class="row"><span>Goal in v{pick}</span><span class="bz-goal">{e(goal_label(prof["goal"]))}</span></div>'
    f'<div class="row"><span>Semester · CPI</span><b>{prof.get("current_semester", 5)} · {prof["cpi"]}</b></div>'
    f'<div class="row"><span>Rejected</span><span>{rej}</span></div>'
    f'<div class="row"><span>The catch</span><span style="text-align:right;max-width:30ch">{e(student["complication"])}</span></div>'
    f'</div></div>', unsafe_allow_html=True)

# ---------------- pending confirmation / last result ----------------
pending = st.session_state.get("pending")
if pending:
    with st.container(border=True):
        st.markdown(f"**Needs your OK:** {pending['message']}")
        st.markdown(changes_html(pending["diff"]), unsafe_allow_html=True)
        st.caption("This is a preview. Nothing is saved until you confirm (goal changes are big, so the buddy asks first).")
        a, b, _ = st.columns([1, 1, 3])
        if a.button("Confirm change", type="primary"):
            out = buddy.handle_event(pending["event"], confirmed=True)
            st.session_state["last"] = out
            st.session_state.pop("pending")
            st.session_state.pop("pick", None)
            st.rerun()
        if b.button("Keep my current plan"):
            st.session_state["last"] = {"status": "kept", "message": "OK, nothing changed. Your current plan stays."}
            st.session_state.pop("pending")
            st.rerun()

last = st.session_state.get("last")
if last and not pending:
    if last["status"] == "applied":
        st.success(f"Saved v{last.get('version', latest)}. {last['message']}")
    elif last["status"] == "blocked":
        st.error("Refused, and logged. " + last["message"])
    elif last["status"] == "invalid":
        st.warning(last["message"])
    else:
        st.info(last["message"])

# ---------------- timeline ----------------
version_by_seq = {v["event_seq"]: v for v in versions}
nodes = []
for evt in events:
    v = version_by_seq.get(evt["seq"])
    if v:
        cls = "sel" if v["version"] == pick else ""
        nodes.append(f'<div class="bz-node {cls}"><b>v{v["version"]}</b><span>{e(event_label(evt["kind"], evt["payload"]))}</span>'
                     f'<div class="fp">{v["fingerprint"]}</div></div>')
    elif evt["kind"].startswith("blocked_"):
        nodes.append(f'<div class="bz-node refused"><b>refused</b><span>{e(event_label(evt["kind"], evt["payload"]))}</span>'
                     f'<div class="fp">event #{evt["seq"]}, no version</div></div>')
st.markdown(f'<div class="bz-line">{"".join(nodes)}</div>', unsafe_allow_html=True)
choice = st.segmented_control("Show version", [v["version"] for v in versions], default=pick,
                              format_func=lambda n: f"v{n}", key=f"seg{latest}")
if choice and choice != pick:
    st.session_state["pick"] = choice
    st.rerun()

tabs = st.tabs(["What happened", "Plan", "Student profile", "History & versions", "Chat", "LLM calls", "How it works"])

# =====================================================================================
# 1. What happened: the engine's steps for the selected version, with the real data
# =====================================================================================
with tabs[0]:
    seq = shown["event_seq"]
    evt = next(x for x in events if x["seq"] == seq)
    before = beliefs_at(ev_rows, prev["event_seq"]) if prev else all_beliefs(kb, [])
    after = beliefs_at(ev_rows, seq)
    new_ev = [r for r in ev_rows if r["event_seq"] == seq]

    st.markdown(f'<div class="bz-h">How v{pick} was made: {e(event_label(evt["kind"], evt["payload"]))}</div>'
                f'<div class="bz-note">Every event goes through the same steps in <code>Buddy.handle_event()</code>. '
                f'Below is what each step did this time, read back from the database.</div>', unsafe_allow_html=True)

    def step(n, title, fn, what, body, quiet=False):
        st.markdown(f'<div class="bz-step {"quiet" if quiet else ""}"><div class="n">{n}</div><div>'
                    f'<h5>{title} <code>{fn}</code></h5><div class="what">{what}</div><div class="body">{body}</div></div></div>',
                    unsafe_allow_html=True)

    # 1 event
    if evt["kind"] == "init":
        step(1, "Student file loaded", "Buddy.start()", "The first version comes from the student file: grades, courses in progress, the goal, and a self-assessment.",
             json_block({k: student[k] for k in ("goal", "cpi", "completed", "in_progress", "self_declared")}))
    else:
        step(1, "Event arrives and is validated", "validate_event()",
             "Every event, from a JSON file, the form, or the LLM reading a chat message, must pass one pydantic model "
             "(<code>Event</code>, unknown fields forbidden) and a check against the knowledge base (the skill, course and goal must exist).",
             json_block(evt["payload"]) + '<div class="bz-note" style="margin-top:.4rem">Passed. Saved to the append-only event log as event #'
             f'{seq}.</div>')

    # 2 profile
    if prev:
        old, new = prev["profile"], shown["profile"]
        rows = []
        if old["goal"] != new["goal"]:
            rows.append(("goal", goal_label(old["goal"]), goal_label(new["goal"])))
        for key in ("rejected", "in_progress"):
            if sorted(old.get(key, [])) != sorted(new.get(key, [])):
                rows.append((key, ", ".join(old.get(key, [])) or "none", ", ".join(new.get(key, [])) or "none"))
        if old["completed"] != new["completed"]:
            rows.append(("completed", ", ".join(f"{k} {v}" for k, v in sorted(old["completed"].items())),
                         ", ".join(f"{k} {v}" for k, v in sorted(new["completed"].items()))))
        body = ('<table class="bz-tbl"><tr><th>field</th><th>before</th><th></th><th>after</th></tr>' +
                "".join(f'<tr><td><b>{e(f)}</b></td><td>{e(a)}</td><td class="bz-arrow">→</td><td>{e(b)}</td></tr>' for f, a, b in rows) +
                "</table>") if rows else '<div class="bz-note">No profile field changed. This event only adds evidence.</div>'
        step(2, "Profile updated", "apply_event()",
             "A pure function: it takes the old profile and the event and returns a new profile plus new evidence. Nothing is saved yet. "
             "Core courses can't be rejected (refused here), and goal changes stop for the student's OK.", body, quiet=not rows)
    else:
        step(2, "Profile created", "Buddy.start()", "The profile starts from the student file.",
             json_block({k: prof[k] for k in ("goal", "cpi", "completed", "in_progress", "rejected")}))

    # 3 evidence
    if new_ev:
        trs = "".join(f'<tr><td>{e(r["skill"])}</td><td>{SOURCE_LABEL[r["source"]]}</td><td class="num">{r["score"]:g}%</td>'
                      f'<td class="num">×{B.WEIGHTS[kb.skills[r["skill"]]["kind"]][r["source"]]:g}</td><td>{e(str(r["ref"]))}</td></tr>' for r in new_ev)
        body = f'<table class="bz-tbl"><tr><th>skill</th><th>source</th><th>score</th><th>weight</th><th>from</th></tr>{trs}</table>'
    else:
        body = '<div class="bz-note">No new evidence. This event changes the profile only, so beliefs stay the same.</div>'
    step(3, "Evidence appended", "store.add_evidence()",
         "Evidence is never edited or deleted, only appended. The weight depends on the source and on the kind of skill: "
         "for implementation skills a course grade counts ×0.2 and a hands-on check ×3, because lab grades can come from AI-written code.",
         body, quiet=not new_ev)

    # 4 beliefs
    moved = [s for s in sorted(kb.skills) if before[s]["score"] != after[s]["score"] or bool(before[s]["conflict"]) != bool(after[s]["conflict"])]
    if moved:
        trs = []
        for s in moved:
            b0, b1 = before[s], after[s]
            flags = []
            if status_of(b0) != status_of(b1):
                flags.append(f'<span class="bz-pill {"del" if status_of(b1) == "weak" else "add"}">{status_of(b0)} → {status_of(b1)}</span>')
            if b1["conflict"]:
                flags.append(f'<span class="bz-pill warn">conflict: grade {b1["conflict"]["grade"]:g} vs test {b1["conflict"]["test"]:g}</span>')
            trs.append(f'<tr><td>{e(s)}</td><td class="num">{b0["score"]:g}%</td><td class="bz-arrow">→</td>'
                       f'<td class="num"><b>{b1["score"]:g}%</b></td><td>{"".join(flags)}</td></tr>')
        body = f'<table class="bz-tbl"><tr><th>skill</th><th>before</th><th></th><th>after</th><th></th></tr>{"".join(trs)}</table>'
    else:
        body = '<div class="bz-note">No belief moved.</div>'
    step(4, "Beliefs recomputed", "all_beliefs()",
         f"Belief = weighted average of all evidence, plus a prior of {B.PRIOR_SCORE:g}% with weight {B.PRIOR_WEIGHT:g}, so one piece of evidence "
         f"can't make anyone an expert. Weak below {B.WEAK:g}%, mastered at {B.MASTERED:g}% (implementation skills also need a test). "
         f"A grade and a test more than {B.CONFLICT_GAP:g} points apart is flagged, never silently averaged away. "
         "(\"Before\" for v1 is the prior.)", body, quiet=not moved)

    # 5 planner
    if prev:
        body = changes_html(shown["diff"])
    else:
        body = "".join(f'<div class="bz-chg added"><span class="tag">chose</span>{e(r["item"])}<span class="why">because {e(r["because"])}</span></div>'
                       for r in shown["plan"]["reasons"])
    step(5, "New plan built", "build_plan() + diff_plans()",
         "A deterministic greedy planner: each elective slot gets the course that closes the biggest gap to mastery for the goal. "
         "Ties keep the previous plan's choice, so small events cause small changes. At most one stretch elective per semester (CGPA guard). "
         "NPTEL only if no IIT Patna course covers a skill. Every line below has a reason written by code.", body)

    # 6 checker
    violations = check_plan(kb, prof, shown["plan"])
    rule_ids = ["CORE", "PROGRAMME", "SLOT", "KB", "DUPLICATE", "ALREADY-TAKEN", "REJECTED", "PREREQ", "R-COURSE-CAP", "R-NPTEL", "R-OVERLOAD"]
    bad = {x["rule"] for x in violations}
    body = '<div class="bz-rules">' + "".join(f'<span class="bz-rule {"bad" if r in bad else ""}">{"✕" if r in bad else "✓"} {r}</span>' for r in rule_ids) + "</div>"
    step(6, "Plan checked against the rules", "check_plan()",
         "Rules live in code, not in the LLM. Three are real IIT Patna rules quoted from the ordinance and the NPTEL guideline (R-…); "
         "the others keep the plan consistent with the KB. If any rule fails, the version is not saved and the student never sees that plan. "
         "Try breaking a plan yourself in How it works.", body)

    # 7 explanation
    step(7, "Explained to the student", "Buddy.explain()",
         "The reasons are written by code. The LLM may only reword them, and a guard throws its text away if it mentions a course that "
         "isn't in the diff. If the LLM is down, the code's own sentence is shown.", f'<div class="bz-quote">{e(shown["message"])}</div>')

    # 8 saved
    step(8, f"Saved as v{pick}", "store.save_version()",
         "A full snapshot of profile and plan, linked to the event that caused it. The fingerprint is a hash of the plan; the planner never "
         "reads the clock, so the same events always give the same fingerprints (see History & versions → Replay).",
         f'<span class="bz-pill ev">fingerprint {shown["fingerprint"]}</span><span class="bz-pill mute">caused by event #{seq}</span>'
         f'<span class="bz-pill mute">{e(shown["created_at"])}</span>')

# =====================================================================================
# 2. Plan board
# =====================================================================================
def course_cell(item, cls=""):
    if not item["code"]:
        return f'<div class="bz-c free"><span class="slot">{e(item["slot"])}</span>your choice</div>'
    c = kb.courses[item["code"]]
    extra = " nptel" if c["kind"] == "nptel" else ""
    return (f'<div class="bz-c {cls}{extra}" title="{e(c["ltpc"])} · skills: {e(", ".join(c["skills"]))}">'
            f'<span class="slot">{e(item["slot"])} · {c["credits"]:g} cr · {e(c["kind"])}</span>'
            f'<span class="code">{e(item["code"])}</span>{e(c["title"])}</div>')


def render_board(plan, base):
    base_codes = {i["code"] for items in base["semesters"].values() for i in items if i["code"]} if base else set()
    new_codes = {i["code"] for items in plan["semesters"].values() for i in items if i["code"]}
    rows = []
    for sem, items in sorted(plan["semesters"].items()):
        cells = [course_cell(i, "added" if base and i["code"] and i["code"] not in base_codes else "") for i in items]
        if base:
            cells += [course_cell(pi, "removed") for pi in base["semesters"].get(sem, []) if pi["code"] and pi["code"] not in new_codes]
        rows.append(f'<div class="bz-sem"><h4>Sem {sem}<small>{SEM_NAMES.get(sem, "")}</small></h4><div class="bz-items">{"".join(cells)}</div></div>')
    st.markdown("".join(rows), unsafe_allow_html=True)


def listed(plan, base, key, fmt):
    old = {fmt(x) for x in base[key]} if base else set()
    new = [fmt(x) for x in plan[key]]
    lis = [f'<li class="{"added" if base and n not in old else ""}">{n}</li>' for n in new]
    lis += [f'<li class="removed">{o}</li>' for o in sorted(old - set(new))]
    return f'<ul class="bz-list">{"".join(lis) or "<li>Nothing here right now.</li>"}</ul>'


with tabs[1]:
    others = [v["version"] for v in versions if v["version"] != pick]
    c0, c1 = st.columns([2, 3])
    with c0:
        base_num = st.selectbox("Compare with", [None] + others, index=(others.index(pick - 1) + 1) if pick > 1 else 0,
                                format_func=lambda n: "nothing (plain plan)" if n is None else f"v{n}", key=f"cmp{pick}")
    base = by_num[base_num]["plan"] if base_num else None
    plan = shown["plan"]
    st.markdown(f'<div class="bz-h">Plan v{pick}' + (f' compared with v{base_num}' if base_num else "") + '</div>'
                + ('<div class="bz-note">Green = in this version but not in the other; struck through = in the other but not here. '
                   'Hover a course for its L-T-P-C and skills. Blue edge = NPTEL.</div>' if base else ""), unsafe_allow_html=True)
    render_board(plan, base)
    l, r = st.columns(2, gap="large")
    with l:
        st.markdown('<div class="bz-h">Practice and checks</div>', unsafe_allow_html=True)
        st.markdown(listed(plan, base, "practice", lambda p: f'Practise <b>{e(p["skill"])}</b>: <a href="{e(p["url"])}" target="_blank">{e(p["title"])}</a>')
                    + listed(plan, base, "checks", lambda c: f'Hands-on check <b>{e(c["skill"])}</b>: {e(c["why"])}'), unsafe_allow_html=True)
    with r:
        st.markdown('<div class="bz-h">Milestones</div>', unsafe_allow_html=True)
        st.markdown(listed(plan, base, "milestones", lambda m: f'<b>{e(m["when"])}</b>: {e(m["what"])}'), unsafe_allow_html=True)
    if plan["warnings"]:
        st.markdown('<div class="bz-h">Warnings</div>', unsafe_allow_html=True)
        for w in plan["warnings"]:
            st.markdown(f'<div class="bz-warn">{e(w)}</div>', unsafe_allow_html=True)
    st.markdown('<div class="bz-h">Why these electives</div><div class="bz-note">Written by code, not the LLM.</div>', unsafe_allow_html=True)
    st.markdown("".join(f'<div class="bz-chg added"><span class="tag">{e(rr["item"].split(" ")[0])}</span>{e(rr["item"])}'
                        f'<span class="why">because {e(rr["because"])}</span></div>' for rr in plan["reasons"]), unsafe_allow_html=True)

# =====================================================================================
# 3. Student profile: beliefs over time, the maths, the evidence ledger
# =====================================================================================
def spark(skill, series, sel_index):
    """Small SVG line of one skill's belief over versions, with the 50/75 lines."""
    w, h, pad = 210, 64, 6
    n = len(series)
    xs = [pad + (w - 2 * pad) * (i / (n - 1) if n > 1 else 0.5) for i in range(n)]
    y = lambda s: h - pad - (h - 2 * pad) * s / 100
    pts = " ".join(f"{x:.1f},{y(s['score']):.1f}" for x, s in zip(xs, series))
    cur = series[sel_index]
    color = {"weak": "#B4442E", "mastered": "#0F8A6B", "unknown": "#8A93A6", "ok": "#1E2A44"}[status_of(cur)]
    dots = "".join(f'<circle cx="{x:.1f}" cy="{y(s["score"]):.1f}" r="{4.5 if i == sel_index else 2.5}" fill="{color if i == sel_index else "#fff"}" '
                   f'stroke="{color}" stroke-width="1.6"><title>v{i + 1}: {s["score"]:g}%</title></circle>' for i, (x, s) in enumerate(zip(xs, series)))
    svg = (f'<svg viewBox="0 0 {w} {h}" width="100%" height="{h}" role="img" aria-label="{e(skill)} belief over versions">'
           f'<rect x="0" y="{y(B.MASTERED):.1f}" width="{w}" height="{y(B.WEAK) - y(B.MASTERED):.1f}" fill="#F6F8FB"/>'
           f'<line x1="0" x2="{w}" y1="{y(B.WEAK):.1f}" y2="{y(B.WEAK):.1f}" stroke="#B4442E" stroke-opacity=".35" stroke-dasharray="3 3"/>'
           f'<line x1="0" x2="{w}" y1="{y(B.MASTERED):.1f}" y2="{y(B.MASTERED):.1f}" stroke="#0F8A6B" stroke-opacity=".45" stroke-dasharray="3 3"/>'
           f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2"/>{dots}</svg>')
    flag = f'<span class="bz-flag">conflict</span>' if cur["conflict"] else ""
    return (f'<div class="bz-spark"><div class="t"><span>{e(kb.skills[skill]["label"])}{flag}</span><b>{cur["score"]:g}%</b></div>'
            f'<div class="k">{e(skill)} · {kb.skills[skill]["kind"]} · {status_of(cur)}</div>{svg}</div>')


with tabs[2]:
    goal = kb.goals[prof["goal"]]
    series_all = [beliefs_at(ev_rows, v["event_seq"]) for v in versions]
    sel_i = [v["version"] for v in versions].index(pick)
    st.markdown(f'<div class="bz-h">Beliefs for the goal "{e(goal["label"])}", across every version</div>'
                f'<div class="bz-note">Each line is one skill from v1 to v{latest}; the big dot is v{pick}. The band is between weak ({B.WEAK:g}%) '
                f'and mastered ({B.MASTERED:g}%). Grey = no evidence yet, so the belief sits at the {B.PRIOR_SCORE:g}% prior. '
                'These thresholds are assumptions for this build, not fitted to data.</div>', unsafe_allow_html=True)
    order = sorted(goal["required"], key=lambda s: series_all[sel_i][s]["score"])
    st.markdown('<div class="bz-grid">' + "".join(spark(s, [b[s] for b in series_all], sel_i) for s in order) + "</div>", unsafe_allow_html=True)

    l, r = st.columns([1, 1], gap="large")
    with l:
        st.markdown(f'<div class="bz-h">Show the maths for one skill (v{pick})</div>', unsafe_allow_html=True)
        sk = st.selectbox("Skill", order, format_func=lambda s: f"{s} · {kb.skills[s]['label']}", key=f"math{pick}")
        kind = kb.skills[sk]["kind"]
        items = [x for x in ev_rows if x["skill"] == sk and x["event_seq"] <= shown["event_seq"]]
        trs = [f'<tr><td>prior ("we don\'t know yet")</td><td class="num">{B.PRIOR_SCORE:g}</td><td class="num">×{B.PRIOR_WEIGHT:g}</td>'
               f'<td class="num">{B.PRIOR_SCORE * B.PRIOR_WEIGHT:g}</td></tr>']
        tot, wt = B.PRIOR_SCORE * B.PRIOR_WEIGHT, B.PRIOR_WEIGHT
        for x in items:
            w = B.WEIGHTS[kind][x["source"]]
            tot, wt = tot + w * x["score"], wt + w
            src, ref = SOURCE_LABEL[x["source"]], str(x["ref"])
            label = ref if ref.lower().startswith(src.split()[0]) else f"{src}: {ref}"
            trs.append(f'<tr><td>{e(label)}</td><td class="num">{x["score"]:g}</td>'
                       f'<td class="num">×{w:g}</td><td class="num">{w * x["score"]:g}</td></tr>')
        bb = series_all[sel_i][sk]
        trs.append(f'<tr><td><b>belief = {tot:g} / {wt:g}</b></td><td></td><td class="num">{wt:g}</td><td class="num"><b>{bb["score"]:g}%</b></td></tr>')
        st.markdown(f'<table class="bz-tbl"><tr><th>evidence</th><th>score</th><th>weight</th><th>score × weight</th></tr>{"".join(trs)}</table>',
                    unsafe_allow_html=True)
        verdict = [f'status: <b>{status_of(bb)}</b>']
        if kind == "impl" and not bb["has_test"]:
            verdict.append("not tested yet, so it can't count as mastered (implementation skill)")
        if bb["conflict"]:
            verdict.append(f'grade {bb["conflict"]["grade"]:g} vs test {bb["conflict"]["test"]:g}: more than {B.CONFLICT_GAP:g} apart, flagged and re-check scheduled')
        st.markdown('<div class="bz-note">' + " · ".join(verdict) + f'</div><div class="bz-note">Why this skill matters for the goal: {e(goal["required"][sk])}</div>',
                    unsafe_allow_html=True)
    with r:
        st.markdown(f'<div class="bz-h">Profile in v{pick}</div>', unsafe_allow_html=True)
        comp = ", ".join(f"{k} ({v})" for k, v in sorted(prof["completed"].items()))
        st.markdown(f'<table class="bz-tbl"><tr><td>goal</td><td><b>{e(goal_label(prof["goal"]))}</b></td></tr>'
                    f'<tr><td>completed</td><td>{e(comp)}</td></tr><tr><td>in progress</td><td>{e(", ".join(prof["in_progress"]))}</td></tr>'
                    f'<tr><td>rejected</td><td>{e(", ".join(prof.get("rejected", [])) or "none")}</td></tr>'
                    f'<tr><td>CPI</td><td>{prof["cpi"]}</td></tr></table>', unsafe_allow_html=True)
        st.markdown(f'<div class="bz-h">Evidence ledger up to v{pick}</div><div class="bz-note">Append-only. The version column says which event added the row.</div>',
                    unsafe_allow_html=True)
        seq_to_v = {v["event_seq"]: v["version"] for v in versions}
        st.dataframe([{"added in": f"v{seq_to_v.get(x['event_seq'], '?')}", "skill": x["skill"], "source": SOURCE_LABEL[x["source"]],
                       "score": x["score"], "weight": B.WEIGHTS[kb.skills[x["skill"]]["kind"]][x["source"]], "from": str(x["ref"])}
                      for x in ev_rows if x["event_seq"] <= shown["event_seq"]], hide_index=True, width="stretch", height=300)

# =====================================================================================
# 4. History & versions
# =====================================================================================
with tabs[3]:
    st.markdown('<div class="bz-h">Every version</div><div class="bz-note">Nothing is overwritten. Each version is a full snapshot that points to the event that caused it.</div>',
                unsafe_allow_html=True)
    ev_by_seq = {x["seq"]: x for x in events}
    st.dataframe([{"version": f"v{v['version']}", "caused by": event_label(v["event_kind"], v["event_payload"]), "event #": v["event_seq"],
                   "changes": len(v["diff"]), "fingerprint": v["fingerprint"], "saved at (UTC)": v["created_at"]} for v in versions],
                 hide_index=True, width="stretch")

    st.markdown('<div class="bz-h">The event log</div><div class="bz-note">Also append-only. Refused requests are kept too: they are logged but make no version.</div>',
                unsafe_allow_html=True)
    st.dataframe([{"event #": x["seq"], "kind": x["kind"], "result": f"v{version_by_seq[x['seq']]['version']}" if x["seq"] in version_by_seq else "refused, no version",
                   "payload": json.dumps(x["payload"], ensure_ascii=False)} for x in events], hide_index=True, width="stretch")

    l, r = st.columns(2, gap="large")
    with l:
        st.markdown('<div class="bz-h">Compare any two versions</div>', unsafe_allow_html=True)
        nums = [v["version"] for v in versions]
        a1, a2 = st.columns(2)
        va = a1.selectbox("From", nums, index=0, format_func=lambda n: f"v{n}", key="cmpA")
        vb = a2.selectbox("To", nums, index=len(nums) - 1, format_func=lambda n: f"v{n}", key="cmpB")
        st.markdown(changes_html(diff_plans(kb, by_num[va]["plan"], by_num[vb]["plan"], f"the events between v{va} and v{vb}")), unsafe_allow_html=True)
    with r:
        st.markdown('<div class="bz-h">Replay check: same events, same plans</div>'
                    '<div class="bz-note">Rebuilds every version from the event log in a fresh in-memory database with the LLM switched off, '
                    'then compares fingerprints with the saved ones. Costs zero tokens.</div>', unsafe_allow_html=True)
        if st.button("Replay all events now"):
            again = replay_fingerprints()
            rows = [{"version": f"v{v['version']}", "saved": v["fingerprint"], "replayed": again.get(v["version"], "missing"),
                     "match": "✓" if again.get(v["version"]) == v["fingerprint"] else "✕"} for v in versions]
            st.dataframe(rows, hide_index=True, width="stretch")
            if all(x["match"] == "✓" for x in rows):
                st.success(f"All {len(rows)} versions reproduced exactly.")
            else:
                st.error("Some fingerprints differ.")

# =====================================================================================
# 5. Chat
# =====================================================================================
with tabs[4]:
    st.markdown('<div class="bz-note">Report a result, reject a course, change your goal, ask why your plan changed, or ask a side question. '
                'The LLM only turns your message into an event (validated like any other) or answers a question; the plan is still made by code. '
                'If the LLM is down, a keyword parser handles the common cases.</div>', unsafe_allow_html=True)
    log = st.session_state.setdefault("chat", [])
    for role, text, meta in log:
        with st.chat_message(role):
            st.write(text)
            if meta:
                st.caption(meta)
    msg = st.chat_input("e.g. I scored 30% on the data-structures check · why did my plan change?")
    if msg:
        log.append(("user", msg, ""))
        st.session_state.pop("pick", None)
        out = buddy.chat(msg)
        meta = f"understood by: {out.get('parsed_by', '?')}"
        if out.get("kind") == "event":
            meta += " · event: " + json.dumps(out.get("event"), ensure_ascii=False)
        if out.get("status") == "needs_confirm":
            st.session_state["pending"] = out
            log.append(("assistant", "That's a goal change, so I need your OK first. See the box at the top.", meta))
        else:
            if out.get("status"):
                st.session_state["last"] = out
            log.append(("assistant", out.get("reply") or out.get("message"), meta + (f" · answered by: {out['source']}" if out.get("source") else "")))
        st.rerun()

# =====================================================================================
# 6. LLM calls
# =====================================================================================
with tabs[5]:
    st.markdown('<div class="bz-h">The four LLM jobs</div>', unsafe_allow_html=True)
    st.markdown('<table class="bz-tbl"><tr><th>call</th><th>what it does</th><th>guard</th><th>if it fails</th></tr>'
                '<tr><td><code>parse_message</code></td><td>chat text → an event or a question (JSON)</td><td>pydantic + KB validation; one repair try</td><td>keyword parser</td></tr>'
                '<tr><td><code>explain_change</code></td><td>rewords the code-made diff</td><td>discarded if it names a course not in the diff</td><td>code\'s sentence</td></tr>'
                '<tr><td><code>answer_side_question</code></td><td>answers using the code-built summary</td><td>summary only from validated fields</td><td>"can\'t answer now" + summary</td></tr>'
                '<tr><td><code>explain_history</code></td><td>answers why/when questions</td><td>history fetched by code, notes left out</td><td>the raw history lines</td></tr>'
                '</table><div class="bz-note">Retries: 429, timeouts and server errors, max 3 tries, waits for retry-after. A bad key is never retried. '
                'Identical calls are cached in SQLite, so a repeat costs 0 new tokens.</div>', unsafe_allow_html=True)
    rows = buddy.store.token_summary()
    st.markdown('<div class="bz-h">Token use per call type</div>', unsafe_allow_html=True)
    if rows:
        st.dataframe(rows, width="stretch", hide_index=True)
        st.markdown('<div class="bz-h">Every call</div>', unsafe_allow_html=True)
        st.dataframe([{k: c[k] for k in ("id", "name", "model", "prompt_tokens", "completion_tokens", "latency_ms", "attempts", "cache_hit", "estimated", "outcome")}
                      for c in reversed(buddy.store.llm_calls())], hide_index=True, width="stretch", height=280)
    else:
        st.info("No LLM calls yet. Set LLM_MODEL in .env (and the provider key), then use the Chat tab or send an event.")

# =====================================================================================
# 7. How it works
# =====================================================================================
with tabs[6]:
    st.markdown('<div class="bz-h">One path for every event</div>'
                '<div class="bz-flow">'
                '<div>event<small>JSON · form · chat</small></div><span>→</span><div>validate<small>Event + KB</small></div><span>→</span>'
                '<div>apply<small>apply_event()</small></div><span>→</span><div>evidence<small>append-only</small></div><span>→</span>'
                '<div>beliefs<small>all_beliefs()</small></div><span>→</span><div>plan<small>build_plan()</small></div><span>→</span>'
                '<div>check<small>check_plan()</small></div><span>→</span><div>diff<small>diff_plans()</small></div><span>→</span>'
                '<div>explain<small>LLM rewords, or code</small></div><span>→</span><div>save version<small>snapshot + fingerprint</small></div></div>'
                '<div class="bz-note">Code decides; the LLM only reads chat and rewords. If the checker finds a broken rule, the version is not saved.</div>',
                unsafe_allow_html=True)

    l, r = st.columns(2, gap="large")
    with l:
        st.markdown('<div class="bz-h">Event types</div>', unsafe_allow_html=True)
        st.markdown('<table class="bz-tbl"><tr><th>type</th><th>what it changes</th><th>special</th></tr>'
                    '<tr><td>test_result</td><td>adds tested evidence (weight ×3 for implementation)</td><td>can raise a grade-vs-test conflict</td></tr>'
                    '<tr><td>grade</td><td>adds graded evidence; moves the course to completed</td><td></td></tr>'
                    '<tr><td>self_declared</td><td>adds low-weight evidence (×0.5)</td><td>never enough for mastery alone</td></tr>'
                    '<tr><td>reject_course</td><td>course leaves the plan; planner finds a replacement</td><td>core courses refused; NPTEL may fill the gap</td></tr>'
                    '<tr><td>undo_reject</td><td>course can be recommended again</td><td></td></tr>'
                    '<tr><td>change_goal</td><td>new required skills; all evidence and rejections carry over</td><td>asks for confirmation first</td></tr></table>',
                    unsafe_allow_html=True)
        st.markdown('<div class="bz-h">Belief weights (live from beliefs.py)</div>', unsafe_allow_html=True)
        st.markdown('<table class="bz-tbl"><tr><th>skill kind</th><th>course grade</th><th>hands-on check</th><th>self-declared</th></tr>' +
                    "".join(f'<tr><td>{k}</td><td class="num">×{w["graded"]:g}</td><td class="num">×{w["tested"]:g}</td><td class="num">×{w["self_declared"]:g}</td></tr>'
                            for k, w in B.WEIGHTS.items()) +
                    f'</table><div class="bz-note">Prior {B.PRIOR_SCORE:g}% × {B.PRIOR_WEIGHT:g} · weak &lt; {B.WEAK:g}% · mastered ≥ {B.MASTERED:g}% · '
                    f'conflict gap {B.CONFLICT_GAP:g}. All are assumptions for this build, kept as named constants so they can be tuned with real data.</div>',
                    unsafe_allow_html=True)
    with r:
        st.markdown('<div class="bz-h">The real IIT Patna rules in the checker</div>', unsafe_allow_html=True)
        for rid, rule in kb.rules.items():
            src = rule.get("source", {})
            st.markdown(f'<div class="bz-quote"><b>{e(rid)}</b>: "{e(rule["text"])}"<div class="bz-note" style="margin:.2rem 0 0">'
                        f'Source: {e(src.get("doc", "").split("/")[-1])}, §{e(str(src.get("section", "-")))}, p{e(str(src.get("page", "-")))} · '
                        f'checked as {e(json.dumps(rule.get("check", {})))}</div></div>', unsafe_allow_html=True)

    st.markdown('<div class="bz-h">Try to break a plan</div><div class="bz-note">Take the current plan, tamper with it on purpose, and run '
                '<code>check_plan()</code> on it. This is what stops a bad plan from ever being saved.</div>', unsafe_allow_html=True)
    cur_plan, cur_prof = state["plan"], state["profile"]
    tamper = st.radio("Tamper", ["Drop core CS3202 from semester 6", "Re-take a finished course (CS1201) in semester 7",
                                 "Put GenAI (CS4202) in semester 6, before its prerequisite", "Put a rejected course back"],
                      horizontal=False, label_visibility="collapsed")
    if st.button("Run the checker on the tampered plan"):
        p = json.loads(json.dumps(cur_plan))
        if tamper.startswith("Drop core"):
            p["semesters"]["6"] = [i for i in p["semesters"]["6"] if i["code"] != "CS3202"]
        elif tamper.startswith("Re-take"):
            p["semesters"]["7"].append({"slot": "DE-II", "code": "CS1201"})
        elif tamper.startswith("Put GenAI"):
            p["semesters"]["6"] = [i if i["slot"] != "DE-I" else {"slot": "DE-I", "code": "CS4202"} for i in p["semesters"]["6"]]
        else:
            if not cur_prof.get("rejected"):
                st.info("Nothing is rejected yet. Press demo event 2 first.")
                p = None
            else:
                code = cur_prof["rejected"][0]
                for sem in ("8", "7", "6"):
                    for i in p["semesters"][sem]:
                        if i["slot"] != "core" and code in next((s["options"] for s in kb.programme["semesters"][sem]["slots"] if s["slot"] == i["slot"]), []):
                            i["code"] = code
        if p is not None:
            found = check_plan(kb, cur_prof, p)
            if found:
                st.markdown("".join(f'<div class="bz-chg removed"><span class="tag">{e(x["rule"])}</span>{e(x["message"])}</div>' for x in found),
                            unsafe_allow_html=True)
                st.caption(f"{len(found)} violation(s). In the real flow this plan raises PlanError and is never saved.")
            else:
                st.warning("The checker found nothing for this tamper (the change didn't land in this plan).")

    st.markdown('<div class="bz-h">What the LLM sees right now</div><div class="bz-note">A small summary built by code from validated fields, '
                'sent on every chat call. The history below is fetched only for why/when questions. Neither is written by the LLM, so facts '
                'can\'t silently drop out and chat text can\'t smuggle in instructions.</div>', unsafe_allow_html=True)
    s1, s2 = st.columns(2)
    s1.code(build_summary(kb, state["profile"], state["beliefs"], state["plan"]), language=None)
    s2.code(fetch_history(buddy.store) or "(no history yet)", language=None)
