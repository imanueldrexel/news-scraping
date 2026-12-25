# SRC-91 (#659) -- BLOOMBERGTECHNOZ: a multi-author wire byline stays as the first body paragraph
Status: in-qa
Round: 0 / 3
Red commit: 9f8ce04
Contract frozen: 2026-12-25

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a `detail-in` body whose first paragraph is the three-author byline above, when `_get_whole_text` runs, then the first paragraph returned is the lede. | tests/unit/test_src91_acceptance.py::test_ac1_* | dev: yes |
| AC2 | unit | Given a first paragraph that is a real lede sentence ending in "Bloomberg News." with a full stop, when `_get_whole_text` runs, then that sentence is kept. | tests/unit/test_src91_acceptance.py::test_ac2_* | dev: yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src91_acceptance.py -q`

## Out of scope
- Byline lines of other agencies; editor initials and the "Dengan asistensi" credit; re-extracting stored rows.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-25 dev: red 9f8ce04. The byline pattern capped the text before "Bloomberg" at 60 characters (the live byline has more); a longer line now counts only when a dash precedes the agency. Targeted Technoz tests and the QA repro pass; full tests/unit is recorded in SRC-93's ledger.
