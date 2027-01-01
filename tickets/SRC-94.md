# SRC-94 (#662) -- KATADATA: extracted bodies open with the article's headline
Status: qa-passed
Round: 1 / 3
Red commit: cd40077
Contract frozen: 2026-12-26

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the 3 saved KATADATA pages, when the crawler extracts them, then no body's first line equals its headline. | unit (3 pages); no-removal mutant red; live: 12 of 12 pages lose exactly the headline line | yes |
| AC2 | unit | Given the same pages, when the crawler extracts them, then each body is over 1000 characters and contains no "Baca Juga". | unit (3 pages) | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src94_acceptance.py -q`

## Out of scope
- Other sources' extractors; re-extracting stored rows; the promo lines, which are already excluded.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | AC1 | a first line that only starts with the headline was unpinned; added tests/qa/qa_20261226 | covered |

## Dev log (newest first, 1-3 lines per session)
- 2026-12-26 QA r1 PASS (531b701).
- 2026-12-26: built (8ec3285), not labelled ready-for-qa: QA queue at its limit. SRC-88, SRC-94 and the QA follow-up tests 29 passed.
