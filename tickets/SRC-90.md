# SRC-90 (#657) -- IDNFINANCIALS: co-authored initials "(DH/MT)" stay glued to the last sentence of the body
Status: qa-passed
Round: 1 / 3
Red commit: a88e351
Contract frozen: 2026-12-26

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given an article body whose last paragraph ends ". (DH/MT)" or is only "(DH/MT)", when `_get_whole_text` runs, then the last line ends at the sentence and holds no "DH/MT". | unit; old-pattern mutant red; live: 14 of 15 pages had trailing initials removed, nothing else | yes |
| AC2 | unit | Given a last paragraph ending "Bank Indonesia (BI)." or "… (TLKM/EXCL).", when `_get_whole_text` runs, then the line is returned unchanged. | unit | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src90_acceptance.py -q`

## Out of scope
- Other outlets' initials; related-headline lists inside weekly digest articles; repairing rows already stored.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | AC2 | a ticker closing an unpunctuated sentence was unpinned; added tests/qa/qa_20261226 | covered |

## Dev log (newest first, 1-3 lines per session)
- 2026-12-26 QA r1 PASS (531b701). Stored rows ending in a parenthesis: only the two co-author endings change.
- 2026-12-26: built (7d73ced). SRC-87 and SRC-90 tests 23 passed.
