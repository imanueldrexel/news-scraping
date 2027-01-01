# SRC-80 (#629) -- A served page that finishes after the wall's first 403s restarts the throttle streak: those 403 rows are cooldown-stamped
Status: qa-passed (round 1, 2026-12-09; issue stays open until the owner approves landing imanueldrexel/src-80-throttle to dev)
Round: 1 / 3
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
| N1 | 1 | NIT | - | M4 (`self._cutoff = max(self._cutoff, start_tick)` -> `self._cutoff = start_tick`) survives: equivalent mutant. Every streak entry that outlived an earlier cutoff is already above it, so filtering by start_tick alone gives the same streak; differential fuzz of the guard vs the mutant over 20,000 random begin/record schedules (streak 3, 30 ids) found 0 divergences. The max() is redundant, not a defect. | not filed | noted |

## Dev log (newest first, 1-3 lines per session)
- 2026-12-09 QA r1 (99c9c9b): verify 50 passed rc 0; Verify + test_dbt90 + repo hygiene: 62 passed; repo_rules rc 0; tests/unit 5317 passed, 6 skipped, 0 failed; no tampering since 6555021 (empty diff); dev..HEAD leaves test_source_throttle.py, test_dbt90_acceptance.py, crawler_service_impl.py untouched and touches only throttle.py, crawler.py, qa_mutation_runner.py, test_src80_acceptance.py and this ledger. Mutants in a git-archive scratch copy (removed after; control 52 passed): M1 crawler begin->should_fetch -> 20 red (AC1 x20); M2 filter->streak.clear() -> 23 red (AC1 x20 + guard tests); M3 filter removed -> 8 red (AC2 guard/service + 5 test_any_other_outcome_breaks_the_streak); M4 cutoff not monotonic -> survives, equivalent (N1); M5 streak stamped with start_tick -> 1 red (AC1 began-first guard test); M6 cutoff=end_tick -> 23 red. Edges (scratch, parallel): AC1 _LateServedLoader max_worker=4 200/200 and max_worker=8 100/100 with 0 stamps/strikes, attempted 12, trip 22; AC2 403s at calls 4-6 before the wall, max_worker=4, 100/100 stamp exactly [4,5,6], no strike, trip 22. One NIT (N1). PASS.
- 2026-12-09 handoff: Interrogate on df03c7c: Antigravity 0 findings; Claude AC1 400/400 clean (800/800 combined stress runs at max_worker 4 and 8 with jitter, 0 stamps, trip=22); both retargeted mutants killed; happens-before overlap boundary accepted by the coordinator as the concurrency contract. ticket.py verify SRC-80 rc 0 (50 passed); repo_rules rc 0; red test unchanged since 6555021.
- 2026-12-09: Red 6555021 (24 failed, 2 passed: record_fetch_error([13..20], 'HTTP 403') in all 20 AC1 repeats; ThrottleGuard.begin missing). Fix 3feb102: ThrottleGuard.begin/record stamp logical ticks; a non-throttle outcome evicts only streak entries that ended at or before its start tick; Crawler calls begin; src55_no_skip/src55_streak_not_reset retargeted and both killed (8 and 26 failures). Verify: 50 passed; with DBT-90 + repo hygiene: 62 passed; tests/unit: 5317 passed, 6 skipped.
