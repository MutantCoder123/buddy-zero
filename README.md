# Buddy Zero (mini PS, Adaptation track)

A learning buddy for one IIT Patna B.Tech CSE student. It keeps a plan for semesters VI to VIII, and when something happens (a bad hands-on check, a course the student doesn't want, a new goal) it changes the plan, keeps the old version, and says what changed and why.

Built 5 to 6 Nov 2026 with Claude Code as the coding agent. I made the decisions listed below; the agent wrote most of the code and all of the UI. Details on who did what are further down.

## run

```
pip install -r requirements.txt
python -m buddy demo        # v1 plan, 3 events, diffs, one refused request, tokens per call
streamlit run app.py        # same thing in a UI
pytest                      # 36 tests, no API key, no network
```

LLM is optional. Put `LLM_MODEL` and the key in `.env` (see `.env.example`). I tested with `groq/openai/gpt-oss-20b` on the Groq free tier. With no model set everything falls back to code and the demo still runs, same plans.

## the student

Made up, grades invented. 3rd year CSE, sem 5, CPI 7.6, wants MS / research in robotics and AI. The catch: did most course labs with an AI coding agent. Grades look fine, can't actually implement things alone. I picked this one because it's a real problem, and because it means grades and real ability disagree, which gives the buddy something to adapt to.

## decisions I made and why

**Skills are split into concept and implementation.** The agent gave this as one of the options for modelling skills and I went with it. `dsa_concepts` and `dsa_impl` are different skills. Every skill in `data/goals.json` has a kind, `concept` or `impl`, and the kind decides how evidence is weighted.

**A grade is not a valid score for implementation.** This was my main argument. Lab exams get crammed the night before, regular labs are done with AI, and the viva stays at the surface. So a good grade says almost nothing about whether you can build it. For impl skills a course grade counts x0.2 and a hands-on check counts x3. For concept skills grade and test both count x1. Self-declared is x0.5 for both. The first draft had the grade at 0.3; I pushed it down to 0.2 after arguing this. Regular lab marks are not used as evidence at all.

**Every skill starts at 50%.** Belief = weighted average of the evidence plus a starting 50 that counts like one piece of evidence:

```
belief = (50*1 + sum(score*weight)) / (1 + sum(weight))
```

Without the 50, one grade of 90 makes the belief 90 and the skill looks mastered from a single lab grade, which is exactly the problem this student has. 50 is the middle, it means "don't know yet", and it fades out as real evidence comes in. Weak is `< 50` (strict), so a skill with no evidence is "unknown", not weak. Mastered is >= 75, and impl skills also need at least one real test. These numbers are my assumptions, not fitted to any data, and the code says so.

Example from the demo: `dsa_impl` from grades BB and BC is (50 + 16 + 14) / 1.4 = 57.1. After a 30% hands-on check it's (50 + 16 + 14 + 90) / 4.4 = 38.6, so weak. The grade said 80 and the test said 30, more than 30 apart, so it's flagged as a conflict instead of quietly averaged.

**Protect CGPA, but keep it light.** I asked for this. The agent first planned "max N lab-heavy courses per semester", then found every DE elective in our data is 3-0-0-3 with no lab, so that rule would do nothing. Changed to: at most one "stretch" elective per semester (a course that needs a skill the student is weak in), and the plan warns to do the practice first.

**Code decides, the LLM only talks.** I didn't want the LLM anywhere near the plan or the rules. It can't be trusted with credit maths and it isn't repeatable.

**No LangChain or agent framework.** The LLM has four fixed jobs, there's no tool loop to run. A framework would hide the prompts, retries and token counts, which are the things I need to show and change live. pydantic is used in one place only (the event model), because it came with LiteLLM anyway and that's where untrusted input comes in.

**Hand-written goal to skills map.** My first idea was an LLM tool that searches trusted sources for the skills a goal needs and saves them. No time for it, so the map is written by hand. It's in the upgrade list.

**UI in Streamlit, fully built by the AI agent.** The UI isn't what I'm judged on, so I let the agent do it and say so here and in the app. All the logic is in `buddy/`. Later I asked for a much richer UI that shows every step of the adaptation, and the agent rebuilt it.

Other calls I made: Adaptation track, IIT Patna CSE as the programme, keep my planning notes out of the repo, default events for the demo.

## how one event goes through the code

Everything goes through `Buddy.handle_event()` in `buddy/engine.py`:

1. `validate_event()` (events.py): pydantic `Event` model, unknown fields not allowed, then a check that the skill / course / goal actually exists in the KB.
2. `apply_event()`: pure function, old profile + event -> new profile + new evidence. Nothing saved yet. A core course can't be rejected (refused here), and a goal change returns "needs confirm".
3. `build_plan()` (planner.py) with the beliefs from `all_beliefs()` (beliefs.py), including the new evidence.
4. `check_plan()` (checker.py). If any rule fails it raises and nothing is saved, so a bad plan never reaches the student or the DB.
5. `diff_plans()`: code compares old and new plan and writes a reason for each change.
6. Save the event and the evidence (append only).
7. `explain()`: the LLM rewords the diff. If its text mentions a course code that isn't in the diff, it's thrown away and the code's own sentence is used.
8. `save_version()`: full snapshot of profile + plan + diff + a fingerprint, pointing at the event that caused it.

The plan is built and checked before anything is saved. A refused request is still logged as an event, but no version is made.

## the planner and how it's checked

`build_plan()`: for each skill the goal needs, gap = 75 - belief. Skills taught by core and in-progress courses count as covered. Then greedy: try every free elective slot with every course that could fill it, skip rejected / already taken / missing prereq / second stretch in the same semester, pick the one that closes the most gap, repeat until nothing helps. Ties go to whatever the previous plan had (so small events give small diffs), then the earlier semester, then the course code. If a needed skill still has no IIT Patna course, NPTEL goes in the earliest free elective slot, only within the 8 credit limit. Then practice items for weak skills, hands-on checks for impl skills only known from grades, and warnings for conflicts and for what a rejection costs.

Greedy isn't always optimal. Here it's 2 x 2 x 2 = 8 combinations, so brute force would work too. I kept greedy because every pick comes with a one-line reason and the tie-break keeps plans stable. With the full catalogue I'd use a solver.

Checking: `check_plan()` runs 11 rules on every plan. 3 are real IIT Patna rules quoted word for word with page numbers: max 6 lecture and 4 lab courses per semester (Ordinance 7.3), NPTEL only for electives and max 8 credits (NPTEL guideline items 7 and 9), an extra course needs CPI >= 8 (Ordinance 8.4c). The other 8 keep the plan consistent with the KB: core present, valid slot, prerequisite in an earlier semester, nothing rejected, nothing taken twice, and so on. `tests/test_checker.py` feeds it 11 deliberately broken plans and checks each is caught by the right rule.

## deterministic part vs LLM part

Deterministic (no LLM): beliefs, plan, rules, diff, reasons, history. Nothing in the planner reads the clock and the plan has no timestamps, so the same events always give the same plan. The fingerprint is a sha256 of the plan JSON. The demo always gives v1 to v4 = `d326f8127b316692`, `21d7152e92551469`, `efc23f4215e12451`, `4097e29b9c74c8d2`, with the LLM on or off. `test_same_input_same_plan` runs the story twice, and the UI has a replay button that rebuilds everything from the event log with the LLM off.

LLM part: four call types, prompts in `buddy/prompts.py`. The LLM has no tools. Which call happens is decided by plain `if`s in `engine.py`:

- event from a button / file / CLI -> `handle_event()` -> `explain_change` (only if the diff isn't empty)
- chat message -> `chat()` -> `parse_message` first, which returns intent `event`, `why` or `question`
  - event -> the parsed event goes through the same `validate_event()` -> `handle_event()` -> `explain_change`
  - why (or a regex in `context.py` finds why/when/what changed) -> history fetched from SQLite -> `explain_history`
  - anything else -> `answer_side_question` with a short summary built by code

Everything around the LLM is in `buddy/llm.py`: LiteLLM, temperature 0, retries for 429 / timeout / server errors (max 3, waits `retry-after`, else 2-4-8 s), no retry for a bad key. Broken JSON gets fences stripped, then one repair call, then the code fallback. Answers are cached in SQLite by a hash of model + messages + params, so a repeat costs 0 tokens. Every call is logged with tokens (marked as estimated if the provider sends none). If the LLM is down, chat falls back to a small keyword parser and explanations fall back to the code's text.

What the LLM sees is built by code, not an LLM summary: a short summary every time, and the history only for why-questions. An LLM summary can drop facts (forget a rejection and recommend the course again), drifts, costs tokens every turn, and is a path for prompt injection. Free-text notes are kept out of the history prompt.

Tokens per call, real Groq run (avg in / out): parse_message 545 / 144, explain_change 257 / 332, answer_side_question 364 / 383, explain_history 465 / 236. 0.6 to 2.3 s each, 8 calls, 0 retries, 0 fallbacks. Second run of the demo: all from cache.

## the adaptation steps (the demo)

- v1: plan from grades. Picks CS3205 (DE-I), CS4203 and CS4207 (sem 8) because they close the biggest gaps; sem 7 slots stay free because nothing in our data helps there.
- event 1, hands-on DS check 30%: dsa_impl 57.1 -> 38.6, conflict flagged, practice + re-check added. Courses don't change, because no remaining elective teaches it and the tie-break keeps old choices.
- event 2, reject CS4207 drone course: it's gone, no IIT Patna option covers robotics anymore, so NPTEL robotics is offered in sem 7 under the NPTEL rule.
- event 3, goal change to a software job: asks for confirmation first with a preview. Then CS4215 in, the stat-ML elective and NPTEL out, milestones swap. Evidence and the CS4207 rejection carry over.
- trying to drop core CS3202: refused with the reason, logged, no version.

Events and evidence are append-only in SQLite. Every version is a snapshot linked to its event, so "why did my plan change" always has an answer and history can be replayed.

## what went wrong on the way

- The agent wrote a test expecting one 90% grade to make a concept skill mastered. With the 50 start it's (50+90)/2 = 70, not 75. pytest caught it, the test was wrong, not the code.
- First version of a rule text was a paraphrase. Replaced all three with the exact quotes from the ordinance / guideline.
- The agent called the NPTEL course number "verified" when it had only seen it in search results. Corrected. It's still unverified, see below.
- UI: the title got cut off and the "Start over" button text was invisible. Fixed after a screenshot check.
- A security review after the first commits found a comment in `context.py` saying chat text can't reach the prompt, but the free-text note could. Fixed: history now sends only KB-checked fields, the note is capped at 200 chars, the Streamlit server listens on localhost only. Two tests added.
- The commits hung because my git config signs commits with GPG and the agent couldn't type the passphrase. I typed it.
- I found the new UI wouldn't scroll on my screen. The agent had only tested it in a very tall browser window. It removed the sideways-scrolling timeline.

## not done / not sure

- Prerequisites are inferred from course order, the curriculum doesn't list them. Skills per course are our reading of the syllabus.
- NPTEL course 107106090 and its 3 credits are not checked against the NPTEL catalogue yet.
- Weights and thresholds are assumptions.
- The buddy doesn't run the hands-on check itself, the score comes in as an event. Next step would be a small task graded by hidden pytest, no LLM grading.
- One student only. No dates on evidence, so no recency and no spaced revision yet. `hours_per_week` in student.json isn't used.
- First upgrade I'd do: a Beta model per skill so the buddy also says how sure it is, not just a number.

Demo video: a real recording of the app with annotations, cut together by the agent with OpenFilm because I ran out of time.

## files

- `data/`: courses, programme layout, rules, goals and skills, the student, 3 demo events. Typed from the official PDFs, sources in `data/sources.md`.
- `buddy/kb.py` load + validate the KB, fails at start if something doesn't match
- `buddy/beliefs.py` evidence -> belief
- `buddy/planner.py` the plan
- `buddy/checker.py` the rules
- `buddy/events.py` event model, apply, diff
- `buddy/engine.py` the flow above + chat routing
- `buddy/store.py` SQLite: events, evidence, versions, LLM log, LLM cache
- `buddy/llm.py`, `prompts.py`, `context.py` the LLM side
- `buddy/cli.py` the CLI, `app.py` the UI (AI built)
- `tests/` 36 tests, fake LLM for 429s, timeouts, broken JSON, injection
