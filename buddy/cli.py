"""Command-line interface. `python -m buddy demo` runs the whole story in one command.

Commands: demo, init, event <file>, chat "<message>", plan, history, diff <v1> <v2>, tokens, reset.
The Streamlit UI (app.py) calls the same Buddy methods; this file stays plain so it's easy to
change live.
"""
import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

from .engine import Buddy
from .events import diff_plans
from .kb import DATA_DIR, load_kb
from .llm import LLM
from .store import Store


def make_buddy(db=None):
    load_dotenv()
    store = Store(db) if db else Store()
    kb = load_kb()
    return Buddy(kb, store, LLM(store))


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def print_plan(buddy, state):
    kb, plan = buddy.kb, state["plan"]
    print(f"\n=== Plan v{state['version']}  (goal: {kb.goals[plan['goal']]['label']}, fingerprint {state['fingerprint']}) ===")
    for sem, items in sorted(plan["semesters"].items()):
        cells = [f"{i['code']} {kb.courses[i['code']]['title']}" if i["code"] else f"{i['slot']}: your choice" for i in items]
        print(f"  Sem {sem}: " + " | ".join(cells))
    for p in plan["practice"]:
        print(f"  Practice [{p['skill']}]: {p['title']} - {p['url']}")
    for c in plan["checks"]:
        print(f"  Check [{c['skill']}]: {c['why']}")
    for m in plan["milestones"]:
        print(f"  Milestone {m['when']}: {m['what']}")
    for w in plan["warnings"]:
        print(f"  ! {w}")


def print_diff(diff):
    for c in diff:
        print(f"  {c['change']:>8}  {c['item']}  <- {c['because']}")


def print_tokens(store):
    rows = store.token_summary()
    if not rows:
        print("No LLM calls logged (LLM disabled or not used).")
        return
    print(f"{'call':<24}{'calls':>6}{'avg in':>8}{'avg out':>8}{'avg total':>10}{'cached':>8}{'fallback':>9}")
    for r in rows:
        est = " (estimated)" if r["any_estimated"] else ""
        print(f"{r['name']:<24}{r['calls']:>6}{r['avg_prompt']:>8.0f}{r['avg_completion']:>8.0f}"
              f"{r['avg_total']:>10.0f}{r['cache_hits']:>8}{r['fallbacks']:>9}{est}")


def cmd_demo(buddy, args):
    student = read_json(DATA_DIR / "student.json")
    state = buddy.start(student)
    print(f"Student: {student['name']}, {student['programme']}, sem {student['current_semester']}")
    print(f"Complication: {student['complication']}")
    print_plan(buddy, state)
    for path in sorted((DATA_DIR / "events").glob("*.json")):
        event = read_json(path)
        print(f"\n>>> Event {path.name}: {json.dumps(event)}")
        out = buddy.handle_event(event, confirmed=True)
        print(f"Buddy: {out['message']}")
        print_diff(out["diff"])
        print_plan(buddy, buddy.state())
    print("\n>>> Impossible request: reject core course CS3202")
    print("Buddy: " + buddy.handle_event({"type": "reject_course", "course": "CS3202"})["message"])
    print("\n=== Tokens per call ===")
    print_tokens(buddy.store)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m buddy", description="Buddy Zero learning buddy")
    parser.add_argument("--db", help="SQLite file (default state/buddy.db)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("demo", help="reset, plan v1, apply the 3 demo events, print diffs and tokens")
    sub.add_parser("init", help="reset and create plan v1 from data/student.json")
    p_event = sub.add_parser("event", help="apply an event JSON file")
    p_event.add_argument("file")
    p_chat = sub.add_parser("chat", help="send one chat message")
    p_chat.add_argument("message")
    sub.add_parser("plan", help="show the latest plan")
    sub.add_parser("history", help="list every plan version and its cause")
    p_diff = sub.add_parser("diff", help="diff two plan versions")
    p_diff.add_argument("v1", type=int)
    p_diff.add_argument("v2", type=int)
    sub.add_parser("tokens", help="average tokens per LLM call type")
    sub.add_parser("reset", help="delete the student's history")
    args = parser.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252
    buddy = make_buddy(args.db)

    if args.command == "demo":
        cmd_demo(buddy, args)
    elif args.command == "init":
        print_plan(buddy, buddy.start(read_json(DATA_DIR / "student.json")))
    elif args.command == "reset":
        buddy.store.reset()
        print("History deleted.")
    elif buddy.state() is None:
        print("No plan yet. Run `python -m buddy init` (or `demo`) first.")
    elif args.command == "event":
        out = buddy.handle_event(read_json(Path(args.file)), confirmed=True)
        print(f"Buddy ({out['status']}): {out['message']}")
        print_diff(out["diff"])
    elif args.command == "chat":
        out = buddy.chat(args.message)
        if out["kind"] == "event" and out["status"] == "needs_confirm":
            print(f"Buddy: {out['message']}")
            print_diff(out["diff"])
            if input("Apply? [y/N] ").strip().lower() == "y":
                out = buddy.handle_event(out["event"], confirmed=True)
                print(f"Buddy: {out['message']}")
        else:
            print(f"Buddy: {out.get('reply') or out.get('message')}")
            print_diff(out.get("diff", []))
    elif args.command == "plan":
        print_plan(buddy, buddy.state())
    elif args.command == "history":
        for v in buddy.store.versions():
            print(f"v{v['version']}  {v['created_at']}  {v['event_kind']} {json.dumps(v['event_payload'])}  [{v['fingerprint']}]")
    elif args.command == "diff":
        a, b = buddy.store.get_version(args.v1), buddy.store.get_version(args.v2)
        if not a or not b:
            print("Unknown version.")
        else:
            print_diff(diff_plans(buddy.kb, a["plan"], b["plan"], f"changes between v{args.v1} and v{args.v2}"))
    elif args.command == "tokens":
        print_tokens(buddy.store)
