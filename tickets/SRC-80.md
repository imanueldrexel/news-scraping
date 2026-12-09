# SRC-80 (#629) -- A served page that finishes after the wall's first 403s restarts the throttle streak: those 403 rows are cooldown-stamped
Status: in-qa
Round: 0 / 3
Red commit: 6555021
Contract frozen: 2026-12-09

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the DBT-90 late-served scenario (served call 12 finishes after calls 13-20), when the run ends, then `record_fetch_error` and `increment_fetch_failures` are not called, and the throttled rows are 13 onward up to the trip. | tests/unit/test_src80_acceptance.py::test_ac1_late_served_page_leaves_the_wall_rows_untouched (x20) + test_ac1_guard_* | yes |
| AC2 | unit | Given a 403 between served pages in request order (`test_a_short_403_run_is_left_to_sys62`, `test_any_other_outcome_breaks_the_streak`), when the run ends, then it is still SYS-62 evidence (those tests still pass). | tests/unit/test_source_throttle.py (unchanged) + tests/unit/test_src80_acceptance.py::test_ac2_* | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src80_acceptance.py tests/unit/test_source_throttle.py -q`

## Out of scope
- The streak length and the throttle reasons (SRC-55, SYS-66).
- Rows already cooldown-stamped in prod.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-12-09 handoff: Interrogate on df03c7c: Antigravity 0 findings; Claude AC1 400/400 clean (800/800 combined stress runs at max_worker 4 and 8 with jitter, 0 stamps, trip=22); both retargeted mutants killed; happens-before overlap boundary accepted by the coordinator as the concurrency contract. ticket.py verify SRC-80 rc 0 (50 passed); repo_rules rc 0; red test unchanged since 6555021.
- 2026-12-09: Red 6555021 (24 failed, 2 passed: record_fetch_error([13..20], 'HTTP 403') in all 20 AC1 repeats; ThrottleGuard.begin missing). Fix 3feb102: ThrottleGuard.begin/record stamp logical ticks; a non-throttle outcome evicts only streak entries that ended at or before its start tick; Crawler calls begin; src55_no_skip/src55_streak_not_reset retargeted and both killed (8 and 26 failures). Verify: 50 passed; with DBT-90 + repo hygiene: 62 passed; tests/unit: 5317 passed, 6 skipped.
