# SRC-65 (#501) -- DETIK: food.detik.com/ramadan (recipes, kuliner) is listed and fetched since SRC-42 lifted `ramadan` from the fleet deny lists
Status: in-qa
Round: 0 / 3
Red commit: e00268e
Contract frozen: 2026-11-21

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the shipped lists, when they are checked, then `category_gate("ramadan", "DETIK")` is `deny` and DETIK's crawler drops a `ramadan` branch. | tests/unit/test_src65_acceptance.py::test_ac1_detik_ramadan_is_denied_and_dropped | yes |
| AC2 | unit | Given the shipped lists, when they are checked, then neither `category_gate("kalam", "SINDONEWS")` nor `category_gate("ramadan", "JPNN")` is `deny` (SRC-42 holds). | tests/unit/test_src65_acceptance.py::test_ac2_src42_names_stay_with_the_probe | yes |
| AC3 | live: `venv\Scripts\python.exe scripts/experiments/probe_branch_scope.py` | Given the change, when the probe runs, then DETIK's kept branch set contains no `ramadan`. | live 2026-11-21: DETIK lists `ramadan` (food.detik.com/ramadan/sitemap_news.xml); 248 listed, 126 kept, `ramadan` not kept | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src65_acceptance.py -q`

## Out of scope
- The 81 DETIK `ramadan` rows already stored (`rejected_filter`, terminal).
- Other sources' `ramadan`/`kalam`/religion leaves; the probe; the gold set.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-11-21: `ramadan` added to SOURCE_SOFT_LEAVES["DETIK"] (category + branch deny for DETIK only). AC2 passed at red (regression guard). Live probe: 248 listed / 126 kept, no `ramadan`.
