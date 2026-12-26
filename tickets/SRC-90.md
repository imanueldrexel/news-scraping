# SRC-90 (#657) -- IDNFINANCIALS: co-authored initials "(DH/MT)" stay glued to the last sentence of the body
Status: in-qa
Round: 0 / 3
Red commit: a88e351
Contract frozen: 2026-12-26

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given an article body whose last paragraph ends ". (DH/MT)" or is only "(DH/MT)", when `_get_whole_text` runs, then the last line ends at the sentence and holds no "DH/MT". | | no |
| AC2 | unit | Given a last paragraph ending "Bank Indonesia (BI)." or "… (TLKM/EXCL).", when `_get_whole_text` runs, then the line is returned unchanged. | | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src90_acceptance.py -q`

## Out of scope
- Other outlets' initials; related-headline lists inside weekly digest articles; repairing rows already stored.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-26: built (7d73ced). SRC-87 and SRC-90 tests 23 passed.
