# SRC-91 (#659) -- BLOOMBERGTECHNOZ: a multi-author wire byline stays as the first body paragraph
Status: qa-passed
Round: 1 / 3
Red commit: 9f8ce04
Contract frozen: 2026-12-25

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a `detail-in` body whose first paragraph is the three-author byline above, when `_get_whole_text` runs, then the first paragraph returned is the lede. | tests/unit/test_src91_acceptance.py::test_ac1_* | QA r1: yes |
| AC2 | unit | Given a first paragraph that is a real lede sentence ending in "Bloomberg News." with a full stop, when `_get_whole_text` runs, then that sentence is kept. | tests/unit/test_src91_acceptance.py::test_ac2_* | QA r1: yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src91_acceptance.py -q`

## Out of scope
- Byline lines of other agencies; editor initials and the "Dengan asistensi" credit; re-extracting stored rows.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | -- | A first paragraph over 60 chars with no full stop ending '- Bloomberg' would be dropped; a byline over 60 chars with no dash is kept. Neither seen in 867 stored rows. | noted |

## Dev log (newest first, 1-3 lines per session)
- 2026-12-25 QA r1 PASS at 56b3a84: AC1, AC2 pass; mutants old 60 cap / full-stop sentence / dashless long branch each fail a test; over 867 stored Technoz rows the new pattern newly removes 3 first paragraphs, all real multi-author bylines; live 130638 starts at the lede. Shared: tests/unit 7108 passed, 8 skipped, 4 failed (the known test_ops70 four); Technoz tests + qa_20261215 209 passed, 3 failed (test_qa_src88_followups headline cases, another source); acceptance tests unchanged since each red commit; merges cleanly with origin/dev 58c39d3 and fix-ops-94-kontan ac391dd.
- 2026-12-25 dev: red 9f8ce04. The byline pattern capped the text before "Bloomberg" at 60 characters (the live byline has more); a longer line now counts only when a dash precedes the agency. Targeted Technoz tests and the QA repro pass; full tests/unit is recorded in SRC-93's ledger.
