# SRC-93 (#661) -- BLOOMBERGTECHNOZ: a timeline and a list inside a longform chapter are missing from the body
Status: in-qa
Round: 0 / 3
Red commit: ef5c898
Contract frozen: 2026-12-25

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a chapter with a timeline list and a bullet list each inside a `div`, when `_get_whole_text` runs, then the timeline descriptions and the bullet items are returned in page order. | tests/unit/test_src93_acceptance.py::test_ac1_* | dev: yes |
| AC2 | unit | Given a chapter with a pull-quote div, a `box-baca` related box and a pager list, when `_get_whole_text` runs, then none of their text is returned. | tests/unit/test_src93_acceptance.py::test_ac2_* | dev: yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src93_acceptance.py -q`

## Out of scope
- Chart images and table-only graphics; the `news`, `referensi`, `green` and 2023-24 longform layouts; re-extracting stored rows.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-25 dev: red ef5c898. The chapter layout read only direct-child p/ul/ol, and both lists are wrapped in a div; a chapter div that holds a ul.list-timeline or ul.list-bullet is now read in page order (p and li, minus box-baca/pager). The timeline's <h3> year labels stay out, like other headings (AC1 names the descriptions).
- 2026-12-25 dev verification at 4a4b35a (covers SRC-91..93): Verify files 3 + 2 + 3 passed; Technoz tests + QA repros 52 passed; tests/unit 7108 passed, 8 skipped, 4 failed (the test_ops70 four, same names as base 938593f: no venv in this worktree); repo_rules []; check_crawlers before and after: OK news 8/4, 100 links, 3/3 (2290ch).
