# Data sources and quality notes

All data comes from IIT Patna's **public** academic pages, checked on **6 Nov 2026**.

| Doc | What we took from it | URL |
|---|---|---|
| Revised NEP-2020 Curriculum (195 pages) | Course codes, titles, L-T-P-C, semester slot, elective groups, minors (CSE section: PDF pages 21–25; common first year: page 1) | https://academics.iitp.ac.in/revised_curriculum/Revised_Curriculumn.pdf |
| B.Tech Ordinances and Regulations | Academic rules (clauses 7.3, 8.4, 8.5) | https://academics.iitp.ac.in/images/regulation/B.Tech_Ordinance_2019_onwards.pdf |
| NPTEL credit-transfer guidelines | NPTEL limits (items 7, 9, 11) | https://academics.iitp.ac.in/files/NPTEL_Guidelines.pdf |
| B.Tech CSE syllabus (97 pages) | Course content, used to *derive* skills | https://academics.iitp.ac.in/revised_syllabus/syllabys/CSE_B.Tech._Program_Done.pdf |

## Files

- `raw/iitp_cse_curriculum_extract.csv`: every CSE row we extracted, with its PDF page, so any value can be spot-checked.
- `raw/rules_candidates.json`: rules quoted word for word, with clause and page.

## How the extract was made

The curriculum PDF's text was extracted with PyMuPDF, and the course rows were parsed by a small script (code, title, L, T, P, C, section, page). Page numbers were checked against the PDF's own "Page N of 195" footer (they match).

## Quality notes (what is official, what is ours)

| Field | Status | Note |
|---|---|---|
| code, title, L-T-P-C, semester slot, elective group, minor membership | **official** | Straight from the curriculum tables |
| credits | **official** | The curriculum uses C = L + T + P/2 (e.g. 3-0-3 → 4.5) |
| prerequisites | **inferred** | The syllabus almost never states them ("Pre-requisite" appears 4 times in 97 pages). We infer them from the curriculum order and the minor sequence, and label each one `inferred` |
| skills | **derived** | Written by us from the syllabus topics, labelled `derived` |

## Known inconsistency between sources

The Ordinance's credit rules use an **old credit system**: 2 credits per lecture hour, 280–300 credits in total, and 30–50 credits per semester (clauses 7.1, 7.2, 8.4(b)). Its header says *"Applicable for 2015 Batch onwards"*, but its file name says *"2019_onwards"*. The **revised NEP-2020 curriculum** gives CSE 167 credits in total and about 17–23 credits per semester. The credit band therefore can't be applied to the new credit numbers. We enforce the **course-count cap (clause 7.3)** instead, because it holds in both systems.
