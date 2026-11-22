# SRC-65 (#501) -- DETIK: food.detik.com/ramadan (recipes, kuliner) is listed and fetched since SRC-42 lifted `ramadan` from the fleet deny lists
Status: qa-passed
Round: 1 / 3
Red commit: e00268e
Contract frozen: 2026-11-21

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the shipped lists, when they are checked, then `category_gate("ramadan", "DETIK")` is `deny` and DETIK's crawler drops a `ramadan` branch. | tests/unit/test_src65_acceptance.py::test_ac1_detik_ramadan_is_denied_and_dropped | yes (QA 11-22: passed; leaf-removed and crawler-deny-removed mutants red) |
| AC2 | unit | Given the shipped lists, when they are checked, then neither `category_gate("kalam", "SINDONEWS")` nor `category_gate("ramadan", "JPNN")` is `deny` (SRC-42 holds). | tests/unit/test_src65_acceptance.py::test_ac2_src42_names_stay_with_the_probe | yes (QA 11-22: passed; ramadan-back-fleet-wide mutant red) |
| AC3 | live: `venv\Scripts\python.exe scripts/experiments/probe_branch_scope.py` | Given the change, when the probe runs, then DETIK's kept branch set contains no `ramadan`. | live 2026-11-21: DETIK lists `ramadan` (food.detik.com/ramadan/sitemap_news.xml); 248 listed, 126 kept, `ramadan` not kept | yes (QA 11-22 LIVE: probe exit 0, DETIK OK 248/122 soft/126 kept; full kept set via list_branches has no ramadan) |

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

## QA round 1 (2026-11-22 16:xx WIB, HEAD fb5bac5, red e00268e) -- PASS
- verify 3 passed; tests/unit 4634 passed, 6 skipped, 2 failed (test_repo_hygiene FileNotFoundError on HANDOFF_*.md deleted uncommitted in the working tree; not this diff). No DB code.
- red-test diff since e00268e: empty.
- Mutants (scratch copy, scripts/experiments/qa_20261122/qa_mutants.py): 3/3 killed.
- AC3 LIVE: `probe_branch_scope.py` exit 0, DETIK OK 248 listed / 122 soft / 126 crawled. The printed kept list is truncated (`+238`), so QA read the full set the same way (CRAWLER_DICT["DETIK"].list_branches(), is_soft_branch/is_archive_branch): `ramadan` listed (https://food.detik.com/ramadan/sitemap_news.xml), not kept; drop_soft_branches drops it.
- Production, read-only: no DETIK `ramadan` row stored by the 11-22 07:00 run (still the 81 from 475167-475247, all rejected_filter, untouched per Out of scope).
- Out of scope: one line set in importance_filter.py (DETIK leaves); other sources, probe and gold untouched. Holds.
- Findings: none.
- PASS.
