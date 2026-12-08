# DBT-90 (#618) -- Flaky again: test_parallel_workers_stop_within_one_worker_pool_of_the_trip failed once in a full unit run after DBT-54
Status: qa-passed (round 1, 2026-12-08)
Round: 1 / 3
Red commit: eb93400
Contract frozen: 2026-12-08

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given the test's assertions, when one of them fails, then the message includes `loader.calls`, the sorted attempted ids and `batch.failures`, so the next occurrence names its cause. | tests/unit/test_dbt90_acceptance.py::test_ac1_a_broken_bound_names_calls_attempted_ids_and_failures | yes |
| AC2 | run: 5 | Given the next 5 full `tests/unit` runs, when they finish, then this test passes in all 5, or the failing run's message (AC1) is attached here and the bound it broke is fixed or re-derived from SRC-55's requirement. | tests/unit/test_dbt90_acceptance.py::test_ac2_bound_holds_when_a_served_page_finishes_after_the_403s (the repro) + the next 5 full tests/unit runs | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_source_throttle.py -q`

## Out of scope
- The throttle itself (SRC-55): no evidence it misbehaves.
- Other timing-sensitive tests.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | -- | the re-derived check now allows batch-1 rows to be cooldown-stamped (record_fetch_error); the product behaviour is tracked as SRC-80 #629, not a test defect | logged |

## Dev log (newest first, 1-3 lines per session)
- 2026-12-08: Cause reproduced: served call 12 finishing after the batch-1 403s restarts the completion-order streak, so the trip lands at fetch 30 > the old 22+max_worker bound. Bound re-derived (trip in 22..20+STREAK, calls <= trip+max_worker-1, stamps only in batch 1); the message names loader.calls, sorted attempted ids, failures. Stamped batch-1 rows filed as SRC-80 (#629). 8 concurrent runs 8/8 green; AC2 = the next 5 full runs.
- 2026-12-08 QA r1 (fdec9be): verify 24 passed; no tampering since eb93400; fix is test-only (throttle untouched, Out of scope kept). AC2: 5 QA full tests/unit runs at fdec9be, the wall test passed in all 5 (run 1 alone 5285 passed; runs 2-3 live tree and 4-5 scratch copy, two suites at once; live 5285 passed each, scratch's 14 failures are git-history/venv/data fixtures only, the same 14 both times, none throttle). Mutants M1 (no message) M2 (failures not in message) M3 (old 22+max_worker bound, 3/3) M4 (no fetch error allowed) all red. PASS.
